# ============================================================
# SMART CLASSROOM - Model Playground (AI Model page, Stage B)
#
# Real FER2013 TEST pictures with their FER+ labels (10 annotators each), classified by the REAL deployed
# classifier (v3 + v6b) through the Model Intelligence Service (classify_faces). Everything happens in memory:
# no picture is ever written to disk, exported or sent anywhere. Data: dataset/FERPlus/playground_test.npz
# (tools/models/build_playground_data.py: FER+ majority is one of the 7 classes, no tie).
#
#   sample(mode, focus)        7 random pictures: one per class ("seven") or any class ("random"); focus = one class
#   cards(indices, classifier) the real predictions + FER+ agreement + v3 / v6b parts + sentences (numbers only)
#   stress(index, kind, cl.)   the same picture with ONE fixed image change, both run through the real model
# Sentences are keys + numbers (translated on the page); they only describe the measured numbers.
# ============================================================

import base64
import os
import random
import threading

import numpy as np

import config
from core.engagement import EMOTIONS

DATA_FILE = os.path.join(config.BASE_DIR, "dataset", "FERPlus", "playground_test.npz")
CARDS = 7
CLOSE_MARGIN = getattr(config, "PLAYGROUND_CLOSE_MARGIN", 0.10)       # top two closer than this -> "uncertain"
LOW_CONFIDENCE = config.SUPERVISOR_LOW_CONFIDENCE                        # the existing low-confidence threshold
SPLIT_SHARE = 0.5                                                        # annotators: top label <= 50 % -> "split"
TRANSFORMS = ("original", "low_light", "bright_light", "low_contrast", "blur", "low_resolution")
_data = None
_data_lock = threading.Lock()
busy = threading.Lock()                     # one playground request at a time (repeated clicks cannot run in parallel)
_random = random.SystemRandom()             # truly random, never seeded, never filtered by correctness


class DataMissing(Exception):
    """The playground data file was not made (tools/models/build_playground_data.py) or the dataset is not here."""


def data():
    global _data
    with _data_lock:
        if _data is None:
            if not os.path.exists(DATA_FILE):
                raise DataMissing(DATA_FILE)
            with np.load(DATA_FILE) as d:
                _data = {k: d[k] for k in d.files}
        return _data


def class_counts():
    d = data()
    return {e: int((d["ferplus"] == i).sum()) for i, e in enumerate(EMOTIONS)}


def sample(mode="seven", focus=None, rng=None):
    """Indices of 7 pictures. seven: one random picture per FER+ class; random: 7 from all classes;
    focus: 7 random pictures whose FER+ label is that class. Never looks at predictions."""
    rng = rng or _random
    labels = data()["ferplus"]
    if focus in EMOTIONS:
        pool = np.flatnonzero(labels == EMOTIONS.index(focus))
        return [int(i) for i in rng.sample(list(pool), min(CARDS, len(pool)))]
    if mode == "random":
        return [int(i) for i in rng.sample(range(len(labels)), CARDS)]
    return [int(rng.choice(list(np.flatnonzero(labels == i)))) for i in range(len(EMOTIONS))]


def png(face):
    import cv2
    ok, buffer = cv2.imencode(".png", face)                  # in memory only, never written to a file
    return "data:image/png;base64," + base64.b64encode(buffer.tobytes()).decode() if ok else None


def transform(face, kind):
    """One FIXED, real image change on the 48x48 grey picture (before the normal preprocessing).
    No head turn is ever faked by rotating a flat picture."""
    import cv2
    f = face.astype(np.float32)
    if kind == "original":
        out = f
    elif kind == "low_light":
        out = f * 0.4                                         # same factor as the lighting test (x 0.4)
    elif kind == "bright_light":
        out = f * 1.6                                         # same factor as the lighting test (x 1.6)
    elif kind == "low_contrast":
        out = (f - f.mean()) * 0.4 + f.mean()                 # contrast reduced to 40 %
    elif kind == "blur":
        out = cv2.GaussianBlur(f, (0, 0), 1.2)                # Gaussian blur, sigma 1.2 px
    elif kind == "low_resolution":
        small = cv2.resize(f, (16, 16), interpolation=cv2.INTER_AREA)
        out = cv2.resize(small, (48, 48), interpolation=cv2.INTER_LINEAR)   # 16 x 16 pixels, enlarged again
    else:
        raise ValueError(f"unknown transform {kind}")
    return np.clip(out, 0, 255).astype(np.uint8)


def top_two(probs):
    order = np.argsort(probs)[::-1]
    return [(EMOTIONS[int(order[0])], float(probs[order[0]])), (EMOTIONS[int(order[1])], float(probs[order[1]]))]


def agreement(index):
    d = data()
    votes = d["votes"][index].astype(int)
    total = int(votes.sum() + d["other_votes"][index])
    label = EMOTIONS[int(d["ferplus"][index])]
    return {"label": label, "votes": int(votes.max()), "total": total,
            "all": {e: int(v) for e, v in zip(EMOTIONS, votes) if v}}


def sentences(item, label, agree):
    """Short statements built ONLY from the measured numbers (keys + values; the page translates them)."""
    out = []
    (a, pa), (b, pb) = top_two(np.array(item["final"]))
    parts = item.get("parts")
    if parts:
        # value names without digits: the page fills only {letters_and_underscores}
        out.append({"key": "pg_agree" if parts["agree"] else "pg_disagree",
                    "main": parts["v3_top"], "partner": parts["partner_top"]})
        if parts["agree"] and parts["v3_top"] != a:
            # both models said the same, the per-emotion calibration (config.CLASS_BIAS) changed the final order
            out.append({"key": "pg_bias_moved", "main": parts["v3_top"], "label": a})
    if pa - pb < CLOSE_MARGIN:
        out.append({"key": "pg_close", "a": a, "b": b, "pa": round(pa * 100), "pb": round(pb * 100)})
    if pa < LOW_CONFIDENCE:
        out.append({"key": "pg_low_conf", "t": round(LOW_CONFIDENCE * 100)})
    if a != label:
        out.append({"key": "pg_differs"})
    if agree["total"] and agree["votes"] / agree["total"] <= SPLIT_SHARE:
        out.append({"key": "pg_split", "n": agree["votes"], "total": agree["total"], "label": label})
    return out


def cards(indices, classifier):
    """The 7 cards: picture, FER+ label + annotator agreement, real prediction + calibrated confidence,
    correct / wrong against the FER+ label, v3 and v6b answers, all 7 probabilities, sentences."""
    from web.model_intelligence import classify_faces
    d = data()
    faces = [d["faces"][i] for i in indices]
    results = classify_faces(faces, classifier)
    out = []
    for i, face, item in zip(indices, faces, results):
        agree = agreement(i)
        top, conf = item["top"], max(item["final"])
        parts = item.get("parts")
        out.append({
            "id": int(i), "image": png(face), "label": agree["label"], "agreement": agree,
            "fer2013": EMOTIONS[int(d["fer2013"][i])], "exact_copy": bool(d["exact_copy"][i]),
            "predicted": top, "confidence": round(conf * 100), "correct": top == agree["label"],
            "probabilities": {e: round(p * 100, 1) for e, p in zip(EMOTIONS, item["final"])},
            "top_two": [e for e, _ in top_two(np.array(item["final"]))],
            "v3": parts and {"top": parts["v3_top"], "confidence": round(max(parts["v3"]) * 100)},
            "v6b": parts and {"top": parts["partner_top"], "confidence": round(max(parts["partner"]) * 100)},
            "models_agree": parts["agree"] if parts else None,
            "sentences": sentences(item, agree["label"], agree)})
    return out


def stress(index, kind, classifier):
    """Original vs ONE changed picture, both through the real model (nothing saved)."""
    from web.model_intelligence import classify_faces
    if kind not in TRANSFORMS:
        raise ValueError(kind)
    face = data()["faces"][index]
    changed = transform(face, kind)
    before, after = classify_faces([face, changed], classifier)
    b_top, a_top = before["top"], after["top"]
    b_conf = round(before["final"][EMOTIONS.index(b_top)] * 100)
    a_conf = round(after["final"][EMOTIONS.index(a_top)] * 100)
    same_class_after = round(after["final"][EMOTIONS.index(b_top)] * 100)   # confidence of the ORIGINAL answer
    if a_top != b_top:
        sentence = {"key": "st_changed", "a": b_top, "b": a_top}
    elif abs(same_class_after - b_conf) < 5:
        sentence = {"key": "st_stable", "a": b_top}
    else:
        sentence = {"key": "st_same_conf", "a": b_top, "d": same_class_after - b_conf}
    return {"kind": kind, "original": {"image": png(face), "predicted": b_top, "confidence": b_conf},
            "changed": {"image": png(changed), "predicted": a_top, "confidence": a_conf},
            "confidence_change": same_class_after - b_conf, "expression_changed": a_top != b_top,
            "sentence": sentence}
