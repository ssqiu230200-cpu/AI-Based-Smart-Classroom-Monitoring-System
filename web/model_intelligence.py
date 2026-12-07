# ============================================================
# SMART CLASSROOM - Model Intelligence Service (AI Model page, Stage A, Dec 2026)
#
# ONE place that answers "what does the AI model do and how good is it?" with VERIFIED information only:
#   deployed()        the model set config.py really loads, its fallback, weights, bias, temperatures
#   evaluation(set)   accuracy / macro-F1 / per-emotion numbers of one model set, from the results files
#   runtime_speed()   the last measured runtime and the older benchmark (never measured here)
#   datasets()        face counts of FER2013 / FER+ / RAF-DB / KDEF (results/datasets.json)
#   history()         every model version (reuses web/model_page.history)
#   limitations()     known limits as facts + numbers (the sentences live in the translations)
#   summary_cards()   the 5 cards at the top of the page
#   classify_faces()  per-image outputs: final probabilities + v3 and partner answers + agreement
#
# Rules: every number comes from a results file, config.py or a measurement; each one says which model, dataset,
# partition and metric it is, and whether it is the original split or overlap-filtered (FER+ and RAF-DB: both sets
# from results/overlap/, see overlap(); KDEF: original split only, overlap_checked = False). Missing -> status
# "not_measured" with a reason, never a made-up value. Reading this module never runs the model or a benchmark.
# Measurements only - no explanation text here (texts are in translations/, page "model").
# ============================================================

import datetime
import os

import numpy as np

import config
from core.engagement import EMOTIONS
from web import model_page

# ---------------- model sets ----------------

SET_NAMES = {"v3+v6b_tuned": "v3 + v6b", "v3+v6arch_tuned": "v3 + v6-arch", "v3+v4b": "v3 + v4b", "v3": "v3"}
PARTNERS = {"v3+v6b_tuned": "v6b", "v3+v6arch_tuned": "v6arch", "v3+v4b": "v4b"}
# The one-line fallback of each set (config.py comments: "v3+v6arch_tuned = the previous live mix - FALLBACK")
FALLBACK_SET = {"v3+v6b_tuned": "v3+v6arch_tuned", "v3+v6arch_tuned": "v3+v4b", "v3+v4b": None}

# Where each model set was evaluated: (results file, candidate name, {canonical test: test name in that file}).
# The first source that has a test wins. Same test faces in every file: FER+ test (FER2013 test pictures with the
# FER+ majority labels), RAF-DB test, KDEF test people (never trained on) at 0 / 45 / 90 degrees.
V6B_TESTS = {"ferplus": "FER+ test", "raf": "RAF-DB test", "kdef0": "KDEF 0 deg", "kdef45": "KDEF 45 deg",
             "kdef90": "KDEF 90 deg"}
V4C_TESTS = {"ferplus": "FER+ straight 48 px", "raf": "RAF-DB straight 48 px", "kdef0": "KDEF straight",
             "kdef45": "KDEF 45 deg"}
SOURCES = {
    ("v3+v6b_tuned", "first"): [("model_v6b/comparison.json", "v3 + v6b tuned", V6B_TESTS)],
    ("v3+v6b_tuned", "retuned"): [("model_v6b/comparison.json", "v3 + v6b retuned (live)", V6B_TESTS)],
    ("v3+v6arch_tuned", None): [("model_v6b/comparison.json", "live (v3+v6arch_tuned)", V6B_TESTS),
                                ("model_v4c/final_candidates.json", "v3 + v6arch tuned (best tuned)", V4C_TESTS)],
    ("v3+v4b", None): [("model_v4c/final_candidates.json", "v3 + v4b (live)", V4C_TESTS)],
}
TESTS = {   # canonical test -> dataset, partition, labels (what the number belongs to)
    "ferplus": {"dataset": "FER+", "partition": "FER2013 test (PublicTest + PrivateTest)", "labels": "FER+ majority"},
    "raf": {"dataset": "RAF-DB", "partition": "official test", "labels": "RAF-DB basic"},
    "kdef0": {"dataset": "KDEF", "partition": "14 test people, 0°", "labels": "KDEF posed"},
    "kdef45": {"dataset": "KDEF", "partition": "14 test people, 45°", "labels": "KDEF posed"},
    "kdef90": {"dataset": "KDEF", "partition": "14 test people, 90°", "labels": "KDEF posed"},
}
ORIGINAL = {"filtering": "original", "overlap_checked": False}    # per test: True once overlap() covers it

# Train/test overlap check (results/overlap/, README.md there): the frozen deployed model re-scored after removing
# test pictures that are exact or near copies (dHash, Hamming <= 6, correlation >= 0.95) of training pictures.
OVERLAP_FILE = os.path.join("results", "overlap", "frozen_eval_dedup.json")
OVERLAP_EXACT_FILE = os.path.join("results", "overlap", "dup_impact.json")
OVERLAP_SETS = {"ferplus": ("FER+ test (all 7,016)", "FER+ test without exact + near copies"),
                "raf": ("RAF-DB test (all 3,068)", "RAF-DB test without exact + near copies")}
OVERLAP_MODEL_SET = ("v3+v6b_tuned", "first")       # the model the overlap files measured

# Runtime measurements: (file, faces key, model set and bias the engine ran with). The Phase 1 benchmark used the
# REAL CameraEngine with config.py as it was on 3 Dec 2026 (LIVE_MODEL_SET "v3+v6b_tuned", first bias - config.py
# unchanged since the phase1-baseline commit) on a synthetic classroom picture.
RUNTIME_FILES = ["phase1_reliability/perf_after_A.json", "phase1_reliability/perf_after_B.json"]
RUNTIME_MODEL = ("v3+v6b_tuned", "first")
BENCHMARK = ("model_v6b/comparison.json", "v3 + v6b retuned (live)", ("v3+v6b_tuned", "retuned"))


def _file_date(name):
    """The date a results file was saved (YYYY-MM-DD), or None."""
    path = os.path.join(config.BASE_DIR, "results", name)
    return datetime.date.fromtimestamp(os.path.getmtime(path)).isoformat() if os.path.exists(path) else None


def _bias_variant(model_set):
    if model_set != "v3+v6b_tuned":
        return None
    return "retuned" if getattr(config, "V6B_BIAS_RETUNED", False) else "first"


def deployed_key():
    """(model set, bias variant) that config.py loads now; ("v3", None) when v3 runs alone."""
    if config.MODEL_MODE != "ensemble_pose":
        return ("v3", None)
    model_set = getattr(config, "LIVE_MODEL_SET", "v3+v4b")
    return (model_set, _bias_variant(model_set))


def deployed():
    """The deployed model and its fallback - only from config.py and the files on disk."""
    model_set, bias = deployed_key()
    partner = PARTNERS.get(model_set)
    files = [config.MODEL_FILES["v3"]] + ([config.MODEL_FILES[partner]] if partner else [])
    fallback = FALLBACK_SET.get(model_set)
    tuned = getattr(config, "ENSEMBLE_TUNED_WEIGHTS", False)
    return {
        "set": model_set, "name": SET_NAMES.get(model_set, model_set), "bias_variant": bias, "partner": partner,
        "files": [{"file": f, "exists": os.path.exists(os.path.join(config.BASE_DIR, f))} for f in files],
        "weights_v3": ({"frontal": config.TUNED_FRONTAL_WEIGHT_V3, "turned": config.TUNED_SIDE_WEIGHT_V3} if tuned else
                       {"frontal": config.ENSEMBLE_FRONTAL_WEIGHT_V3, "turned": config.ENSEMBLE_SIDE_WEIGHT_V3})
                      if partner else None,
        "class_bias": dict(config.CLASS_BIAS) if partner and getattr(config, "CLASS_BIAS_CALIBRATION", False) else None,
        "temperatures": ({k: config.TEMPERATURES.get(k) for k in ("v3", partner) if k}
                         if getattr(config, "TEMPERATURE_SCALING", False) else None),
        "mirror_averaging": config.ENSEMBLE_MIRROR_AVERAGING if partner else config.MIRROR_AVERAGING,
        "image_size": config.IMAGE_SIZE,
        # one line in config.py (LIVE_MODEL_SET) switches back to this set
        "fallback": {"set": fallback, "name": SET_NAMES.get(fallback)} if fallback else None,
        # core/classifier.py: partner file missing -> v4 file; that missing too -> v3 alone
        "file_fallback": [os.path.basename(config.V4_FALLBACK_PATH), "v3 alone"] if partner else None,
        "source": "config.py (LIVE_MODEL_SET, V6B_BIAS_RETUNED)",
    }


# ---------------- evaluation results ----------------

def _per_emotion(confusion):
    """Precision / recall / F1 (%) and test count per emotion, worked out from a confusion matrix (rows = true)."""
    m = np.array(confusion, dtype=float)
    rows = []
    for i, emotion in enumerate(EMOTIONS):
        tp, true, said = m[i, i], m[i].sum(), m[:, i].sum()
        p = 100 * tp / said if said else None
        r = 100 * tp / true if true else None
        f1 = 2 * p * r / (p + r) if p and r else 0.0 if true else None
        rows.append({"emotion": emotion, "precision": None if p is None else round(float(p), 1),
                     "recall": None if r is None else round(float(r), 1), "f1": None if f1 is None else round(float(f1), 1),
                     "count": int(true)})
    return rows


def _find(model_set, bias, test):
    """(result row, file, candidate) of one test for one model set, or (None, reason, None)."""
    sources = SOURCES.get((model_set, bias)) or SOURCES.get((model_set, None))
    if not sources:
        return None, "no_result_file", None
    for name, candidate, tests in sources:
        result = model_page.load_results(name)
        if result is None:
            continue
        cand = next((c for c in result.get("candidates", []) if c["name"] == candidate), None)
        if cand and tests.get(test) in cand.get("tests", {}):
            return cand["tests"][tests[test]], name, cand
    return None, "not_in_file", None


def result(test, model_set=None, bias=None):
    """One verified benchmark number set, e.g. result("ferplus") for the deployed model."""
    if model_set is None:
        model_set, bias = deployed_key()
    row, where, cand = _find(model_set, bias, test)
    info = {"test": test, "model_set": model_set, "model": SET_NAMES.get(model_set, model_set), "bias_variant": bias,
            "metric": "accuracy / macro-F1 (%)", **TESTS[test], **ORIGINAL}
    o = overlap() if test in OVERLAP_SETS and (model_set, bias) == OVERLAP_MODEL_SET else None
    if o and o.get("matches_deployed_model") and test in o:
        info["overlap_checked"] = True
        info["overlap"] = {**o[test]["removed"], "ece_original": o[test]["original"]["ece"], "source": o["source"]}
    if row is None:
        return {**info, "status": "not_measured", "reason": where}
    confusion = row.get("confusion")
    return {**info, "status": "measured", "accuracy": row["accuracy"], "macro_f1": row["macro_f1"],
            "count": int(np.sum(confusion)) if confusion else None, "per_emotion_f1": row.get("per_emotion_f1"),
            "per_emotion": _per_emotion(confusion) if confusion else None, "confusion": confusion,
            "source": f"results/{where}", "candidate": cand["name"], "date": _file_date(where)}


def _load_json(rel):
    import json
    path = os.path.join(config.BASE_DIR, rel)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _overlap_row(row, filtering):
    return {"accuracy": row["accuracy"], "macro_f1": row["macro_f1"], "count": int(row["faces"]),
            "ece": row.get("ece_15_bins", row.get("ece")), "filtering": filtering}


def _overlap_model_matches(model):
    """True when the overlap file measured exactly the deployed weights, bias and temperatures (config.py)."""
    if deployed_key() != OVERLAP_MODEL_SET:
        return False
    bias = [config.V6B_FIRST_BIAS[e] for e in EMOTIONS]
    return (list(model.get("weights", [])) == [config.TUNED_FRONTAL_WEIGHT_V3, config.TUNED_SIDE_WEIGHT_V3]
            and np.allclose(model.get("bias", []), bias)
            and model.get("temperatures") == {"v3": config.TEMPERATURES["v3"], "v6b": config.TEMPERATURES["v6b"]})


def overlap():
    """Original split vs overlap-removed numbers (unchanged from the files), or None when the files are missing."""
    data = _load_json(OVERLAP_FILE)
    if not data:
        return None
    out = {"source": OVERLAP_FILE.replace(os.sep, "/"), "date": _file_date(os.path.join("overlap", "frozen_eval_dedup.json")),
           "method": "dHash, Hamming <= 6, correlation >= 0.95",
           "matches_deployed_model": _overlap_model_matches(data.get("model", {}))}
    for test, (orig, removed) in OVERLAP_SETS.items():
        if orig in data and removed in data:
            out[test] = {"original": _overlap_row(data[orig], "original"),
                         "removed": _overlap_row(data[removed], "exact_and_near_removed")}
    exact = (_load_json(OVERLAP_EXACT_FILE) or {}).get("without_train_duplicates")
    if exact and "ferplus" in out:
        out["ferplus"]["exact_removed"] = _overlap_row(exact, "exact_removed")
    return out


def evaluation(model_set=None, bias=None):
    """Every test of one model set (default: the deployed one)."""
    return {test: result(test, model_set, bias) for test in TESTS}


# ---------------- speed ----------------

def runtime_speed(faces=25):
    """Last measured runtime (Phase 1 benchmark, real engine) and the older 25-face benchmark. Read only."""
    runs = []
    for name in RUNTIME_FILES:
        data = model_page.load_results(name)
        row = (data or {}).get("faces", {}).get(str(faces))
        if row:
            runs.append({"file": f"results/{name}", "started": data.get("started"), "fps": row["fps"]["mean"],
                         "cpu_system_pct": row["cpu_system_pct"]["mean"], "rss_mb": row["rss_mb"]["mean"],
                         "background_cpu_pct": data.get("background_cpu_pct")})
    last = None
    if runs:
        model_set, bias = RUNTIME_MODEL
        last = {"status": "last_runtime" if (model_set, bias) == deployed_key() else "historical",
                "fps": round(sum(r["fps"] for r in runs) / len(runs), 1), "faces": faces, "runs": runs,
                "date": runs[-1]["started"][:10] if runs[-1]["started"] else None, "model_set": model_set,
                "model": SET_NAMES[model_set], "bias_variant": bias, "picture": "synthetic classroom picture",
                "latency_ms": None}             # this benchmark did not record latency
    name, candidate, (model_set, bias) = BENCHMARK
    data = model_page.load_results(name) or {}
    cand = next((c for c in data.get("candidates", []) if c["name"] == candidate), None)
    engine = (cand or {}).get("live_engine_25_faces")
    bench = None
    if engine and faces == 25:
        bench = {"status": "historical_benchmark", "fps": engine["fps"]["mean"], "latency_ms": engine["latency_ms"]["mean"],
                 "faces": 25, "model_set": model_set, "model": SET_NAMES[model_set], "bias_variant": bias,
                 # the bias only re-weights 7 probabilities: same CNNs, same weights, same work per face
                 "same_compute_as_deployed": model_set == deployed_key()[0],
                 "source": f"results/{name}", "date": _file_date(name), "picture": "test pictures"}
    return {"last": last, "benchmark": bench}


# ---------------- datasets, history, limitations ----------------

def datasets():
    return {"rows": model_page.dataset_rows(), "totals": model_page.face_totals(), "source": "results/datasets.json",
            "date": _file_date("datasets.json"),
            "ferplus_is_relabel": True}       # FER+ = new labels for the FER2013 pictures, not new pictures


def history():
    return model_page.history(model_page.load_results("model_report.json"))


def limitations():
    """Known limits as facts with numbers (no sentences here)."""
    out = [{"key": "benchmark_not_classroom"}, {"key": "labels_are_annotations"}]
    o = overlap()
    if not (o and o.get("matches_deployed_model")):
        out.append({"key": "overlap_not_checked"})
    fer = result("ferplus")
    if fer["status"] == "measured" and fer.get("per_emotion_f1"):
        weakest = sorted(fer["per_emotion_f1"].items(), key=lambda kv: kv[1])[:3]
        out.append({"key": "weak_emotions", "test": "ferplus", "values": dict(weakest), "source": fer["source"]})
    side = result("kdef90")
    if side["status"] == "measured":
        out.append({"key": "side_faces", "accuracy": side["accuracy"], "macro_f1": side["macro_f1"],
                    "source": side["source"]})
    return out


# ---------------- the 5 summary cards ----------------

def _benchmark_card(key, test):
    r = result(test)
    card = {"key": key, "model": r["model"], "dataset": r["dataset"], "partition": r["partition"],
            "metric": "accuracy", "filtering": r["filtering"], "overlap_checked": r["overlap_checked"],
            "overlap": r.get("overlap")}
    if r["status"] != "measured":
        return {**card, "status": "not_measured", "reason": r["reason"]}
    return {**card, "status": "current_model", "value": r["accuracy"], "unit": "%", "macro_f1": r["macro_f1"],
            "count": r["count"], "date": r["date"], "source": r["source"]}


def summary_cards():
    """Deployed ensemble · FER+ accuracy · RAF-DB accuracy · speed with 25 faces · side faces (90°)."""
    d = deployed()
    cards = [{"key": "deployed", "status": "current_model", "value": d["name"], "source": d["source"],
              "fallback": d["fallback"]["name"] if d["fallback"] else None,
              "files_ok": all(f["exists"] for f in d["files"])},
             _benchmark_card("ferplus", "ferplus"), _benchmark_card("raf", "raf")]
    speed = runtime_speed(25)
    last, bench = speed["last"], speed["benchmark"]
    if last:
        cards.append({"key": "speed", "status": last["status"], "value": last["fps"], "unit": "FPS", "faces": 25,
                      "model": last["model"], "date": last["date"], "picture": last["picture"],
                      "source": ", ".join(r["file"] for r in last["runs"]),
                      "benchmark": bench and {"fps": bench["fps"], "latency_ms": bench["latency_ms"], "date": bench["date"]}})
    elif bench:
        cards.append({"key": "speed", "status": "historical_benchmark", "value": bench["fps"], "unit": "FPS", "faces": 25,
                      "model": bench["model"], "date": bench["date"], "picture": bench["picture"],
                      "latency_ms": bench["latency_ms"], "source": bench["source"]})
    else:
        cards.append({"key": "speed", "status": "not_measured", "reason": "no_speed_file", "faces": 25})
    side = _benchmark_card("side", "kdef90")
    if side["status"] != "not_measured":
        fallback = d["fallback"]["set"] if d["fallback"] else None
        old = result("kdef90", fallback, None) if fallback else None
        side["previous"] = ({"model": old["model"], "accuracy": old["accuracy"], "status": "historical_benchmark"}
                            if old and old["status"] == "measured" else None)
    cards.append(side)
    return cards


# ---------------- per-image outputs (used by "Try the model"; Stage B playground) ----------------

def classify_faces(grays, classifier):
    """Runs the REAL deployed classifier once on a batch of grayscale faces (memory only) and returns per face:
    final probabilities (what the Live Monitor would use), and - for a two-model set - v3's and the partner's own
    (temperature-scaled) probabilities and whether their top emotions agree. Agreement is not correctness.
    The parts are only reported when they provably belong to THIS batch (the camera thread uses the same object)."""
    import cv2
    size = config.IMAGE_SIZE
    frames = [cv2.cvtColor(cv2.resize(g, (size, size)), cv2.COLOR_GRAY2BGR) for g in grays]
    if not frames:
        return []
    strip = cv2.hconcat(frames)                                     # all faces side by side, like one camera frame
    boxes = [(i * size, 0, size, size) for i in range(len(frames))]
    final = np.asarray(classifier.predict(strip, boxes))
    parts = getattr(classifier, "last_parts", None)
    if parts is not None and not (len(parts[0]) == len(frames) and _parts_match(final, parts, classifier)):
        parts = None
    partner = getattr(classifier, "partner_key", None)
    out = []
    for i, row in enumerate(final):
        item = {"final": [float(x) for x in row], "top": EMOTIONS[int(np.argmax(row))], "parts": None}
        if parts is not None:
            v3, other = parts[0][i], parts[1][i]
            item["parts"] = {"v3": [float(x) for x in v3], "partner": [float(x) for x in other], "partner_name": partner,
                             "v3_top": EMOTIONS[int(np.argmax(v3))], "partner_top": EMOTIONS[int(np.argmax(other))],
                             "agree": int(np.argmax(v3)) == int(np.argmax(other))}
        out.append(item)
    return out


def _parts_match(final, parts, classifier):
    """True when the v3 / partner parts recombine into the final answer (frontal weight, class bias)."""
    from core.classifier import class_bias, v3_weight
    if getattr(classifier, "_run_v5", None) is not None:
        return False                     # three-model mix: parts do not tell the whole story
    weight = v3_weight(None)             # faces given without a head direction count as frontal
    mixed = class_bias(weight * np.asarray(parts[0]) + (1 - weight) * np.asarray(parts[1]), classifier.labels)
    return mixed.shape == final.shape and bool(np.allclose(mixed, final, atol=1e-4))
