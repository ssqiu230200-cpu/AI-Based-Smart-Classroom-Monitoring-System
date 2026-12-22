# ============================================================
# SMART CLASSROOM - RAF-DB checks before Part 2 (no training)
#
# A. Per-emotion F1 of v3, v4b and v3 + v4b on the FER2013 test set with the ORIGINAL labels
#    (is surprise weak there too, or only on RAF-DB?). Pictures used as they are (48 x 48), like Chapter 4.
# B. Crop margin: the YuNet face box made bigger by 0 / 10 / 20 / 30 % (width and height, around its centre),
#    then eyes level + 48 x 48 like the live system - v3 + v4b on the RAF-DB test AND the FER2013 test.
#    FER2013 pictures are already tight 48 x 48 crops: they are enlarged x4 with a copied border so YuNet can find
#    the face (as in tools/datasets/prepare_ferplus.py); a big margin there partly shows the copied border.
#
# The live system is NOT changed. Pictures stay in memory; only numbers are saved.
#
#   python tools\datasets\raf_db_checks.py          (about 10 minutes)
# Output: results\raf_db\checks_before_v5.json
# ============================================================

import glob
import json
import os
import sys

import cv2
import numpy as np
from tensorflow.keras.models import load_model

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from models.classifier import align_face, compiled, temper, v3_weight
from core.head_pose import head_angles
from tools.datasets.raf_db_test import LABELS, PAD, RAF_DIR, OUT, probabilities, read_labels, scores

MARGINS = [0.0, 0.1, 0.2, 0.3]


def fer2013_test():
    """The 7,178 FER2013 test pictures (dataset/FER2013/test, original labels) as 48 x 48 grayscale."""
    faces, truth = [], []
    for index, emotion in enumerate(LABELS):
        for path in sorted(glob.glob(os.path.join(config.BASE_DIR, "dataset", "FER2013", "test", emotion, "*.jpg"))):
            faces.append(cv2.imread(path, cv2.IMREAD_GRAYSCALE))
            truth.append(index)
    return np.array(faces), np.array(truth)


def detect(detector, frame):
    """YuNet's most certain face in a BGR frame: (box, points) or None."""
    detector.setInputSize((frame.shape[1], frame.shape[0]))
    _, found = detector.detect(frame)
    if found is None or len(found) == 0:
        return None
    d = max(found, key=lambda row: row[14])
    return [float(v) for v in d[:4]], [(float(d[i]), float(d[i + 1])) for i in range(4, 14, 2)]


def crop(gray, box, points, margin):
    """The face box made `margin` bigger around its centre, kept inside the frame, eyes turned level, 48 x 48."""
    x, y, w, h = box
    x, y, w, h = x - w * margin / 2, y - h * margin / 2, w * (1 + margin), h * (1 + margin)
    x0, y0 = max(0, int(round(x))), max(0, int(round(y)))
    x1, y1 = min(gray.shape[1], int(round(x + w))), min(gray.shape[0], int(round(y + h)))
    return cv2.resize(align_face(gray, (x0, y0, x1 - x0, y1 - y0), points), (48, 48))


def margin_sets(detector, frames, fallbacks):
    """For every margin: all faces (YuNet + margin, or the fallback picture when YuNet finds nothing) + yaws."""
    sets = {m: [] for m in MARGINS}
    yaws, found = [], 0
    for frame, fallback in zip(frames, fallbacks):
        result = detect(detector, frame)
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        if result is None:
            yaws.append(None)
            for m in MARGINS:
                sets[m].append(fallback)
            continue
        found += 1
        box, points = result
        angles = head_angles(points)
        yaws.append(angles[0] if angles else None)
        for m in MARGINS:
            sets[m].append(crop(gray, box, points, m))
    return {m: np.array(v) for m, v in sets.items()}, yaws, found


def mix(runs, faces, yaws):
    """v3, v4b and the live v3 + v4b mix (temperatures + head-turn weight)."""
    p3, p4b = probabilities(runs["v3"], faces), probabilities(runs["v4b"], faces)
    t3 = config.TEMPERATURES["v3"] if config.TEMPERATURE_SCALING else 1.0
    t4b = config.TEMPERATURES["v4b"] if config.TEMPERATURE_SCALING else 1.0
    weights = np.array([v3_weight(y) for y in yaws])[:, None]
    return {"v3": p3, "v4b": p4b, "v3+v4b": weights * temper(p3, t3) + (1 - weights) * temper(p4b, t4b)}


def main():
    runs = {name: compiled(load_model(os.path.join(config.MODELS_DIR, config.MODEL_FILES[name]), compile=False))
            for name in ("v3", "v4b")}
    detector = cv2.FaceDetectorYN_create(config.YUNET_PATH, "", (200, 200), score_threshold=config.YUNET_SCORE_THRESHOLD)
    report = {}

    # A. FER2013 test, original labels, pictures as they are (no YuNet) - like Chapter 4
    fer_x, fer_y = fer2013_test()
    p = mix(runs, fer_x, [None] * len(fer_x))
    report["A_fer2013_original"] = {m: scores(p[m], fer_y, details=True) for m in p}
    for m in p:
        print("A", m, report["A_fer2013_original"][m]["accuracy"], report["A_fer2013_original"][m]["per_emotion_f1"], flush=True)

    # B. margins - RAF-DB test
    rows = read_labels("test")
    raf_y = np.array([label for _, label in rows])
    pictures = [cv2.imread(os.path.join(RAF_DIR, "aligned", n)) for n, _ in rows]          # memory only
    frames = [cv2.copyMakeBorder(pic, PAD, PAD, PAD, PAD, cv2.BORDER_REPLICATE) for pic in pictures]
    fallbacks = [cv2.resize(cv2.cvtColor(pic, cv2.COLOR_BGR2GRAY), (48, 48)) for pic in pictures]
    sets, yaws, found = margin_sets(detector, frames, fallbacks)
    report["B_raf_db"] = {"found": found, "faces": len(rows), "margins": {}}
    for m in MARGINS:
        report["B_raf_db"]["margins"][str(m)] = scores(mix(runs, sets[m], yaws)["v3+v4b"], raf_y, details=True)
        print("B RAF-DB margin", m, report["B_raf_db"]["margins"][str(m)]["accuracy"],
              report["B_raf_db"]["margins"][str(m)]["macro_f1"], flush=True)
    del pictures, frames, sets

    # B. margins - FER2013 test (enlarged x4 + copied border, like prepare_ferplus.py)
    frames = [cv2.cvtColor(cv2.copyMakeBorder(cv2.resize(f, (192, 192), interpolation=cv2.INTER_CUBIC),
                                              64, 64, 64, 64, cv2.BORDER_REPLICATE), cv2.COLOR_GRAY2BGR) for f in fer_x]
    sets, yaws, found = margin_sets(detector, frames, list(fer_x))
    report["B_fer2013"] = {"found": found, "faces": len(fer_x), "margins": {},
                           "picture_as_is": scores(report_mix_as_is(runs, fer_x), fer_y)}
    for m in MARGINS:
        report["B_fer2013"]["margins"][str(m)] = scores(mix(runs, sets[m], yaws)["v3+v4b"], fer_y, details=True)
        print("B FER2013 margin", m, report["B_fer2013"]["margins"][str(m)]["accuracy"],
              report["B_fer2013"]["margins"][str(m)]["macro_f1"], flush=True)

    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "checks_before_v5.json"), "w") as f:
        json.dump(report, f, indent=2)
    print("Saved results\\raf_db\\checks_before_v5.json")


def report_mix_as_is(runs, faces):
    return mix(runs, faces, [None] * len(faces))["v3+v4b"]


if __name__ == "__main__":
    main()
