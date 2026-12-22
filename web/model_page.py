# ============================================================
# SMART CLASSROOM - "AI Model" page: shows the student's own AI work in the dashboard
#   - the FER2013 dataset, the 4 trained CNNs, the final model's precision / recall / F1,
#     confusion matrix, face detector, speed  (read from results/*.json made by tools/)
#   - "Try the model": the REAL CNN classifies random FER2013 test faces, live.
#     The dataset images are only read; the pictures go to the browser from memory, never saved.
# ============================================================

import base64
import json
import os
import random
import threading

import config
from core.engagement import EMOTIONS, ENGAGEMENT_MAP

_classifier = None                  # loaded once, only when "Try the model" is used (TensorFlow is slow to load)
_classifier_lock = threading.Lock()
_file_lists = {}                    # emotion -> test image names (read once)


def load_results(name):
    path = os.path.join(config.BASE_DIR, "results", name)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _row(rows, angle, size):
    """The row of a size / angle table (results/model_v4b, model_v5) for one head turn and face size."""
    return next((r for r in rows if r["angle"] == angle and r["size"] == size), None)


def _score(result):
    """{"accuracy": 80.0, "macro_f1": 70.6} from a results row (None when missing)."""
    return {"accuracy": result["accuracy"], "macro_f1": result["macro_f1"]} if result else None


# ---------------- Model upgrade (2026-11-20): v3 + v4b -> v3 + v6-arch tuned ----------------
UPGRADE_FILE = "model_v4c/final_candidates.json"        # made by tools/models/final_candidates.py (numbers only)
OLD_MIX, NEW_MIX = "v3 + v4b (live)", "v3 + v6arch tuned (best tuned)"     # candidate names in that file
UPGRADE_TESTS = (("ferplus", "FER+ straight 48 px"), ("raf", "RAF-DB straight 48 px"), ("kdef", "KDEF straight"),
                 ("kdef45", "KDEF 45 deg"), ("ferplus45", "FER+ 45 deg"), ("ferplus20", "FER+ 20 px"))


def new_mix_live():
    """True when config.LIVE_MODEL_SET is the v3 + v6-arch tuned mix (live 2026-11-20 .. 2026-11-22)."""
    return config.MODEL_MODE == "ensemble_pose" and getattr(config, "LIVE_MODEL_SET", "v3+v4b") == "v3+v6arch_tuned"


# ---------------- Side-face model (2026-11-22): v3 + v6-arch tuned -> v3 + v6b tuned ----------------
V6B_FILE = "model_v6b/comparison.json"                  # made by tools/models/v6b_compare.py (numbers only)
V6B_TESTS = (("ferplus", "FER+ test"), ("raf", "RAF-DB test"), ("kdef", "KDEF 0 deg"), ("kdef45", "KDEF 45 deg"),
             ("kdef90", "KDEF 90 deg"))


def v6b_live():
    """True when config.LIVE_MODEL_SET is v3 + v6b tuned (the student's choice on 2026-11-22)."""
    return config.MODEL_MODE == "ensemble_pose" and getattr(config, "LIVE_MODEL_SET", "") == "v3+v6b_tuned"


def v6b_candidates():
    """(previous = v3 + v6-arch tuned, new = v3 + v6b tuned) from results/model_v6b/comparison.json, or (None, None)."""
    result = load_results(V6B_FILE) or {}
    cands = result.get("candidates", [])
    old = next((c for c in cands if c["name"].startswith("live")), None)
    # 2026-11-25: the FIRST tuning is live (FER+ 80.8, RAF-DB 74.6); the re-tuned bias only when
    # config.V6B_BIAS_RETUNED is True (OFF)
    first = next((c for c in cands if c["name"].startswith("v3 + v6b tuned")), None)
    retuned = next((c for c in cands if c["name"].startswith("v3 + v6b retuned")), None)
    new = (retuned or first) if getattr(config, "V6B_BIAS_RETUNED", False) else (first or retuned)
    return old, new


def v6b_upgrade():
    """Previous live mix (v3 + v6-arch tuned) vs v3 + v6b tuned on the same test faces (never used for training or
    tuning): accuracy / macro-F1, angry / fear / disgust / sad F1, angry -> sad, CNN time, live FPS."""
    old, new = v6b_candidates()
    if not (old and new):
        return None

    def engine(c, what):
        return c.get("live_engine_25_faces", {}).get(what, {}).get("mean")

    return {"rows": [{"key": key, "old": _score(old["tests"][test]), "new": _score(new["tests"][test])}
                     for key, test in V6B_TESTS],
            "weak": [{"emotion": e, "ferplus": (old["tests"]["FER+ test"]["per_emotion_f1"][e],
                                                new["tests"]["FER+ test"]["per_emotion_f1"][e]),
                      "kdef45": (old["tests"]["KDEF 45 deg"]["per_emotion_f1"][e],
                                 new["tests"]["KDEF 45 deg"]["per_emotion_f1"][e])}
                     for e in ("angry", "fear", "disgust", "sad")],
            "angry_sad": {t: (old["tests"][test]["angry_as_sad_pct"], new["tests"][test]["angry_as_sad_pct"])
                          for t, test in (("ferplus", "FER+ test"), ("kdef", "KDEF 0 deg"), ("kdef45", "KDEF 45 deg"))},
            "ms": (old.get("ms_per_face"), new.get("ms_per_face")),
            "fps": (engine(old, "fps"), engine(new, "fps")), "latency": (engine(old, "latency_ms"), engine(new, "latency_ms")),
            "weights": new["weights"]}


def mix_name():
    """The name of the live mix shown on the page."""
    if config.MODEL_MODE != "ensemble_pose":
        return "v3"
    if v6b_live():
        return "v3 + v6b"
    return "v3 + v6-arch" if new_mix_live() else "v3 + v4b"


def upgrade():
    """Old live mix (v3 + v4b) vs the new one (v3 + v6-arch tuned) on the SAME test faces, never used for training
    or tuning: accuracy / macro-F1, weak-emotion F1, CNN time, live FPS and ECE. None when the file is missing."""
    result = load_results(UPGRADE_FILE)
    by_name = {c["name"]: c for c in (result or {}).get("candidates", [])}
    old, new = by_name.get(OLD_MIX), by_name.get(NEW_MIX)
    if not (old and new):
        return None

    def f1(c, test, emotion):
        return c["tests"][test]["per_emotion_f1"][emotion]

    return {"rows": [{"key": key, "old": _score(old["tests"][test]), "new": _score(new["tests"][test])}
                     for key, test in UPGRADE_TESTS],
            "weak": [{"emotion": e,
                      "raf": (f1(old, "RAF-DB straight 48 px", e), f1(new, "RAF-DB straight 48 px", e)),
                      "kdef": (f1(old, "KDEF straight", e), f1(new, "KDEF straight", e))}
                     for e in ("fear", "disgust", "angry", "sad")],
            "ms": (old["ms_per_face"], new["ms_per_face"]),
            "fps": (old["live_engine_25_faces"]["fps"]["mean"], new["live_engine_25_faces"]["fps"]["mean"]),
            "latency": (old["live_engine_25_faces"]["latency_ms"]["mean"], new["live_engine_25_faces"]["latency_ms"]["mean"]),
            "ece": (old["tests"]["FER+ straight 48 px"]["ece"], new["tests"]["FER+ straight 48 px"]["ece"]),
            "weights": new["weights"]}


def headline():
    """Top cards: the live mix - FER+ and RAF-DB on near straight 48 px faces, speed with 25 faces and calibration.
    v3 + v6-arch tuned: all from results/model_v4c/final_candidates.json. v3 + v4b (fallback): model_v5/comparison.json
    (the test with the live temperatures), camera_upgrade_speed.json and step_h.json."""
    v6 = v6b_upgrade() if v6b_live() else None
    if v6:                   # v3 + v6b tuned: results/model_v6b/comparison.json; 4th card = side faces (KDEF 90 deg)
        rows = {r["key"]: r for r in v6["rows"]}
        return {"ferplus": rows["ferplus"]["new"], "raf": rows["raf"]["new"], "new_mix": True, "v6b": True,
                "speed": ({"fps": v6["fps"][1], "latency_ms": v6["latency"][1], "old_fps": v6["fps"][0]}
                          if v6["fps"][1] else None),
                "side": {"new": rows["kdef90"]["new"], "old": rows["kdef90"]["old"]}, "ece": None}
    up = upgrade() if new_mix_live() else None
    if up:
        rows = {r["key"]: r for r in up["rows"]}
        return {"ferplus": rows["ferplus"]["new"], "raf": rows["raf"]["new"], "new_mix": True,
                "speed": {"fps": up["fps"][1], "latency_ms": up["latency"][1], "old_fps": up["fps"][0]},
                "ece": {"after": {"ece": up["ece"][1]}, "before": {"ece": up["ece"][0]}}}
    compare, speed, step_h = (load_results("model_v5/comparison.json"), load_results("camera_upgrade_speed.json"),
                              load_results("step_h.json"))
    straight = _row(compare["rows"], 0, 48) if compare else None
    data = {"ferplus": _score(straight["ferplus"]["v3+v4b"]) if straight else None,
            "raf": _score(straight["raf"]["v3+v4b"]) if straight else None,
            "speed": None, "ece": None, "new_mix": False}
    if speed:
        data["speed"] = next((r for r in speed["rows"] if r["picture"].startswith("benchmark")
                              and r["version"] == "all upgrades on"), None)
    if step_h and "temperature" in step_h:
        data["ece"] = step_h["temperature"]["mix"]
    return data


def history(report):
    """Model history: every model I trained or tested, on the same test faces where possible.
    FER+ / FER2013 / RAF-DB columns = near straight 48 px faces with the live face crop (results/model_v4b,
    model_v5, raf_db); the first models were only measured on FER2013 (model_report.json, mirror averaging)."""
    sizes, compare = load_results("model_v4b/size_pose_comparison.json"), load_results("model_v5/comparison.json")
    mix, raf = load_results("model_v5/three_model_mix.json"), load_results("raf_db/part1_cross_dataset.json")
    rows = []
    for m in (report or {}).get("models", []):                   # Baseline, CNN best, V2, V3 (FER2013 only)
        is_v3 = m["file"] == os.path.basename(config.MODEL_PATH)
        rows.append({"name": m["name"], "key": "v3" if is_v3 else None,
                     "original": {"accuracy": round(100 * m["mirror"]["accuracy"], 1),
                                  "macro_f1": round(100 * m["mirror"]["macro_f1"], 1)},
                     "ferplus": None, "raf": None, "status": "in_mix" if is_v3 else "old"})
    v3 = next((r for r in rows if r["key"] == "v3"), None)
    size_row = _row(sizes["rows"], 0, 48) if sizes else None
    raf48 = raf["sizes"].get("48", {}) if raf else {}
    if v3 and size_row:
        v3["ferplus"] = _score(size_row["v3"]["ferplus"])
        v3["raf"] = _score(raf48.get("v3"))
    if size_row:                                                 # v4: replaced by v4b (file kept as fallback)
        rows.append({"name": "CNN V4", "key": "v4", "ferplus": _score(size_row["v4"]["ferplus"]),
                     "original": _score(size_row["v4"]["original"]), "raf": _score(raf48.get("v4")), "status": "fallback"})
    straight = _row(compare["rows"], 0, 48) if compare else None
    if straight:
        for key, status in (("v4b", "in_mix"), ("v3+v4b", "live"), ("v5", "not_used")):
            rows.append({"name": {"v4b": "CNN V4b", "v3+v4b": "V3 + V4b", "v5": "CNN V5"}[key], "key": key,
                         "ferplus": _score(straight["ferplus"][key]), "original": _score(straight["original"][key]),
                         "raf": _score(straight["raf"][key]), "status": status})
        overall = {c["set"]: c for c in compare["checks"]["overall"]}
        rows[-1]["why"] = {"ferplus_before": round(overall["ferplus"]["v3+v4b"], 1),
                           "ferplus_after": round(overall["ferplus"]["v3+v5"], 1),
                           "raf_before": round(overall["raf"]["v3+v4b"], 1), "raf_after": round(overall["raf"]["v3+v5"], 1)}
    straight_mix = _row(mix["rows"], 0, 48) if mix else None
    if straight_mix:
        name = "v3+v4b+v5"
        rows.append({"name": "V3 + V4b + V5", "key": name, "ferplus": _score(straight_mix["ferplus"][name]),
                     "original": _score(straight_mix["original"][name]), "raf": _score(straight_mix["raf"][name]),
                     "status": "not_used", "why_mix": {"accuracy": mix["checks"]["straight_ferplus_accuracy"],
                                                       "fps": mix["checks"]["fps"]}})
    return rows + upgrade_history(rows)


def upgrade_history(rows):
    """Model upgrade rows (results/model_v4c/final_candidates.json, same test faces): v4c, v6-arch and the tuned
    v3 + v6-arch mix. When the new mix is live, v4b and v3 + v4b become the one-line fallback."""
    result = load_results(UPGRADE_FILE)
    by_name = {c["name"]: c for c in (result or {}).get("candidates", [])}
    if NEW_MIX not in by_name:
        return []
    live, v6 = new_mix_live(), v6b_live()
    if live or v6:
        for r in rows:
            if r["key"] in ("v4b", "v3+v4b"):
                r["status"] = "previous"
    arch = "in_mix" if live else "previous" if v6 else "not_used"
    added = []
    for name, key, label, status in (("v4c alone", "v4c", "CNN V4c", "not_used"),
                                      ("v6arch alone", "v6arch", "CNN V6-arch", arch),
                                      (NEW_MIX, "v3+v6arch", "V3 + V6-arch (tuned)", "live" if live else arch)):
        c = by_name.get(name)
        if c:
            added.append({"name": label, "key": key, "ferplus": _score(c["tests"]["FER+ straight 48 px"]),
                          "original": None, "raf": _score(c["tests"]["RAF-DB straight 48 px"]), "status": status})
    if added and added[0]["key"] == "v4c":
        added[0]["why_rule"] = added[0]["ferplus"]["accuracy"]          # v4c alone missed the 80% rule
    # v6b (side faces): results/model_v6b/comparison.json, the same FER+ / RAF-DB test faces
    cands = {c["name"]: c for c in (load_results(V6B_FILE) or {}).get("candidates", [])}
    for name, key, label, status in (("v6b alone", "v6b", "CNN V6b", "in_mix" if v6 else "not_used"),
                                      ((v6b_candidates()[1] or {}).get("name"), "v3+v6b",
                                       "V3 + V6b (tuned)", "live" if v6 else "not_used")):
        c = cands.get(name)
        if c:
            added.append({"name": label, "key": key, "ferplus": _score(c["tests"]["FER+ test"]), "original": None,
                          "raf": _score(c["tests"]["RAF-DB test"]), "status": status})
    return added


def turned_and_far():
    """FER+ macro-F1 of v3 alone vs the live v3 + v4b mix: turned faces (48 px) and far faces (straight).
    v3 from results/model_v4b/size_pose_comparison.json, v3 + v4b (with the live temperatures) from
    results/model_v5/comparison.json - the same test faces."""
    sizes, compare = load_results("model_v4b/size_pose_comparison.json"), load_results("model_v5/comparison.json")
    if not (sizes and compare):
        return None

    def pair(angle, size):
        a, b = _row(sizes["rows"], angle, size), _row(compare["rows"], angle, size)
        return {"v3": _score(a["v3"]["ferplus"]) if a else None,
                "mix": _score(b["ferplus"]["v3+v4b"]) if b else None}

    return {"turned": [{"angle": angle, **pair(angle, 48)} for angle in (0, 15, 30, 45)],
            "far": [{"size": size, **pair(0, size)} for size in (20, 28, 36, 48)]}


def speed_rows():
    """Speed with 25 faces on this laptop (v3 + v4b): the CNN every 1-4 frames (results/speed_part5.json), all camera
    upgrades on (camera_upgrade_speed.json) and the real W6 webcam with one face (w6_camera.json)."""
    part5, upgrade, w6 = (load_results("speed_part5.json"), load_results("camera_upgrade_speed.json"),
                          load_results("w6_camera.json"))
    rows = [{"what": "cnn_every", "n": r["cnn_every_n_frames"], "faces": 25, "fps": r["fps"], "latency_ms": r["latency_ms"]}
            for r in (part5 or {}).get("speed", []) if r["backend"] == "keras"]
    for r in (upgrade or {}).get("rows", []):
        if r["picture"].startswith("benchmark") and r["version"] == "all upgrades on":
            rows.append({"what": "all_on", "faces": 25, "fps": r["fps"], "latency_ms": r["latency_ms"]})
    if w6:
        live = w6["live_monitor_check"]
        rows.append({"what": "w6", "faces": live["students"], "fps": live["fps"], "latency_ms": None})
    up = globals()["upgrade"]()            # the function upgrade() (the name "upgrade" above is a results file)
    if up:                    # model upgrade: old and new mix in the SAME 25-face engine test (results/model_v4c)
        rows.append({"what": "old_mix", "faces": 25, "fps": up["fps"][0], "latency_ms": up["latency"][0]})
        rows.append({"what": "new_mix", "faces": 25, "fps": up["fps"][1], "latency_ms": up["latency"][1]})
    v6 = v6b_upgrade()
    if v6 and v6["fps"][1]:   # side-face model: v3 + v6b in the SAME 25-face engine test as v3 + v6-arch (model_v6b)
        rows.append({"what": "v6b_mix", "faces": 25, "fps": v6["fps"][1], "latency_ms": v6["latency"][1]})
    return rows


DATASET_USED_BY = {"FER2013": "v3", "FER+": "v4, v4b, v4c, v5, v6-arch, v6b", "RAF-DB": "v5, v4c, v6-arch, v6b",
                   "KDEF": "v4c, v6-arch, v6b"}


def dataset_rows():
    """All 4 datasets with face counts (results/datasets.json from tools/datasets/dataset_counts.py), or None."""
    counts = load_results("datasets.json")
    if not counts:
        return None
    return [{"name": name, "train": sum(d["train"].values()), "test": sum(d["test"].values()), "total": d["total"],
             "used_by": DATASET_USED_BY.get(name, ""),
             # Job 4: a full table per dataset - train / test faces of every emotion
             "per_emotion": [{"emotion": e, "train": d["train"].get(e, 0), "test": d["test"].get(e, 0)} for e in EMOTIONS],
             "angles": d.get("angles")} for name, d in counts.items()]


def face_totals():
    """Job 4: real face counts from results/datasets.json (file names + label files, tools/datasets/dataset_counts.py).
    FER+ = the SAME pictures as FER2013 (new labels), so it is not counted again.
    distinct = FER2013 + RAF-DB + KDEF (all angles used: 0, 45 and 90 deg); live_training = the faces v6b (the
    live partner of v3) was trained on (results/model_v6b/training_output.txt numbers, see how_i_trained.md)."""
    counts = load_results("datasets.json")
    if not counts:
        return None
    distinct = sum(counts[name]["total"] for name in ("FER2013", "RAF-DB", "KDEF") if name in counts)
    return {"distinct": distinct, "rounded": distinct // 1000 * 1000, "datasets": len(counts),
            "per_dataset": {name: d["total"] for name, d in counts.items()},
            "live_training": V6B_TRAINING_FACES, "live_training_total": sum(V6B_TRAINING_FACES.values())}


# v6b training faces (train_model_v6b.py output, results/model_v6b/training_output.txt): FER+ train, RAF-DB train,
# KDEF 0 + 45 deg training people, KDEF 90 deg training people
V6B_TRAINING_FACES = {"FER+": 25293, "RAF-DB": 11045, "KDEF 0° + 45°": 2096, "KDEF 90°": 1395}


def login_facts():
    """The Login page's bottom row: FER+ accuracy of the live model and the face totals (None parts -> hidden)."""
    totals = face_totals()
    head = headline() if config.MODEL_MODE == "ensemble_pose" else {}
    return {"ferplus": (head.get("ferplus") or {}).get("accuracy"), "totals": totals}


def page_data():
    """Everything the page shows, from the results/*.json files made by the tools (numbers only).
    Missing files -> None (the page then says which tool to run)."""
    report, bench = load_results("model_report.json"), load_results("benchmark.json")
    raf = load_results("raf_db/part1_cross_dataset.json")
    data = {"emotions": EMOTIONS, "levels": ENGAGEMENT_MAP, "report": None, "bench": bench,
            "mirror": config.MIRROR_AVERAGING, "model_file": os.path.basename(config.MODEL_PATH),
            "model_version": config.MODEL_VERSION, "detector": config.FACE_DETECTOR,
            "image_size": config.IMAGE_SIZE, "smoothing": config.SMOOTHING_WINDOW,
            # the live mix and the steps between camera and engagement (from config.py)
            "live_mix": config.MODEL_MODE == "ensemble_pose",
            "mix_name": mix_name(), "new_mix": new_mix_live(), "upgrade": upgrade(),
            "v6b": v6b_live(), "v6b_upgrade": v6b_upgrade(),
            "live_files": [os.path.basename(config.MODEL_PATH)]
                          + ([os.path.basename(config.V4_MODEL_PATH)] if config.MODEL_MODE == "ensemble_pose" else []),
            "ema": config.EMA_SECONDS if config.SMOOTHING == "ema" else None,
            "quality_gate": config.QUALITY_GATE, "temperature": config.TEMPERATURE_SCALING,
            "far": {"on": config.FAR_FACE_EMOTION, "from": config.MIN_FACE_SIZE_COUNT,
                    "to": config.MIN_FACE_SIZE_EMOTION - 1, "weight": config.FAR_FACE_WEIGHT},
            "side_yaw": config.SIDE_FACE_YAW, "side_mode": getattr(config, "SIDE_FACE_EMOTION", "hidden"), "tiles": config.TILE_EVERY_N_SECONDS if config.TILED_DETECTION else None,
            "cnn_every": config.CNN_EVERY_N_FRAMES,
            "headline": headline(), "history": history(report), "turned_far": turned_and_far(),
            "speed": speed_rows(), "raf_test_faces": raf["test_faces"] if raf else None,
            "datasets": dataset_rows(), "totals": face_totals()}
    # Stage A: the 5 top cards come from the Model Intelligence Service (verified numbers + their status and date)
    from web.model_intelligence import summary_cards
    data["cards"] = {card["key"]: card for card in summary_cards()}
    if not report:
        return _add_intelligence(data)
    key = "mirror" if report.get("mirror_averaging") else "normal"
    live = next((m for m in report["models"] if m["name"] == report.get("live_model")), report["models"][-1])
    final = live[key]
    # Confusion matrix as % of each true emotion (row), for the coloured table
    matrix = [[{"count": n, "pct": round(100 * n / max(1, sum(row)))} for n in row] for row in final["confusion_matrix"]]
    most = max(report["dataset"]["train"].values())
    data["report"] = {
        "test_images": report["test_images"],
        "train_total": sum(report["dataset"]["train"].values()),
        "dataset": [{"emotion": e, "train": report["dataset"]["train"][e], "test": report["dataset"]["test"][e],
                     "bar": round(100 * report["dataset"]["train"][e] / most)} for e in EMOTIONS],
        "models": [{"name": m["name"], "parameters": m["parameters"], "live": m is live,
                    "accuracy": round(100 * m["normal"]["accuracy"], 1), "macro_f1": m["normal"]["macro_f1"],
                    "accuracy_mirror": round(100 * m["mirror"]["accuracy"], 1), "ms": m["ms_per_image_batch"]}
                   for m in report["models"]],
        "live": {"name": live["name"], "file": live["file"], "parameters": live["parameters"],
                 "accuracy": round(100 * final["accuracy"], 1), "macro_f1": round(final["macro_f1"], 2),
                 "per_class": [{"emotion": e, **final["per_class"][e]} for e in EMOTIONS], "matrix": matrix},
        "detectors": report.get("lighting", {}).get("1.0", {}).get("detection_rate"),
        "lighting": [{"factor": k, "accuracy": round(100 * v["accuracy"], 1), **v["detection_rate"]}
                     for k, v in report.get("lighting", {}).items()],
    }
    return _add_intelligence(data)


def _add_intelligence(data):
    """Stage C: the three Model Intelligence tabs (web/model_intelligence.py) - verified numbers only."""
    from web import model_intelligence as mi
    data["intel"] = {"performance": mi.emotion_performance(), "steps": mi.improvement_steps(data),
                     "classroom": mi.classroom_performance(data), "overlap": mi.overlap()}
    data["intel"]["plain"] = mi.plain_summary(data["intel"])       # v1.3.1: the summary cards (chosen, not new)
    return data


# ---------------- Try the model on FER2013 test faces ----------------

def test_folder():
    return os.path.join(config.BASE_DIR, "dataset", "FER2013", "test")


def _images_of(emotion):
    if emotion not in _file_lists:
        folder = os.path.join(test_folder(), emotion)
        _file_lists[emotion] = sorted(n for n in os.listdir(folder)
                                      if n.lower().endswith((".jpg", ".jpeg", ".png"))) if os.path.isdir(folder) else []
    return _file_lists[emotion]


def get_classifier(camera_engine=None):
    """The CNN of the running camera engine, or our own copy (loaded once, ~25 s the first time in demo mode)."""
    global _classifier
    if camera_engine is not None and getattr(camera_engine, "classifier", None) is not None:
        return camera_engine.classifier
    with _classifier_lock:
        if _classifier is None:
            from models.classifier import EmotionClassifier
            _classifier = EmotionClassifier()
        return _classifier


def classifier_name(classifier):
    """Which model answers: "v3 + v6arch" / "v3 + v4b" (the live mix, MODEL_MODE "ensemble_pose") or "v3" (v3 alone)."""
    partner = getattr(classifier, "partner_key", None)
    return f"v3 + {partner}" if getattr(classifier, "_run_v4", None) is not None and partner else "v3"


def try_model(count, classifier, rng=None):
    """Classifies `count` random test faces (random emotions) with the real CNN.
    Returns the faces as PNG data (memory only) with the true and the predicted emotion."""
    import cv2                                   # only needed here
    rng = rng or random.Random()
    choices = [e for e in EMOTIONS if _images_of(e)]
    if not choices:
        raise FileNotFoundError("No FER2013 test images found in dataset/FER2013/test/<emotion>/.")
    faces = []
    for _ in range(count):
        emotion = rng.choice(choices)
        gray = cv2.imread(os.path.join(test_folder(), emotion, rng.choice(_images_of(emotion))), cv2.IMREAD_GRAYSCALE)
        if gray is not None:
            faces.append((emotion, gray))
    # One batch, prepared exactly like the live camera faces (48x48 grayscale, 0-1, mirror averaging) - Stage A:
    # through the Model Intelligence Service, the one place that runs the model for this page
    from web.model_intelligence import classify_faces
    probabilities = [item["final"] for item in classify_faces([g for _, g in faces], classifier)]
    results = []
    for (true, gray), row in zip(faces, probabilities):
        ok, png = cv2.imencode(".png", gray)                       # in memory, never written to a file
        order = sorted(range(len(EMOTIONS)), key=lambda i: -row[i])
        predicted = EMOTIONS[order[0]]
        results.append({
            "image": "data:image/png;base64," + base64.b64encode(png.tobytes()).decode() if ok else None,
            "true": true, "predicted": predicted, "correct": predicted == true,
            "confidence": round(float(row[order[0]]) * 100), "level": ENGAGEMENT_MAP[predicted],
            "top3": [{"emotion": EMOTIONS[i], "pct": round(float(row[i]) * 100)} for i in order[:3]],
        })
    return results
