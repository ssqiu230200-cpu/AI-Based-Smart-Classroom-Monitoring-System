# ============================================================
# SMART CLASSROOM - Camera upgrade 3: does CLAHE help dark / backlit faces? (no training, no camera)
#
# Test faces (memory only): FER2013 test (7,178, original labels, dataset/FER2013/test) and RAF-DB test (3,068, official
# split, prepared like the live system - tools/datasets/raf_db_test.py). Made darker by simulation:
#   normal · dark (x0.5) · very dark (x0.25) · backlit (face dark in the middle, bright around it) · dim + flat
# Each with CLAHE "off" / "dark" (only faces with mean < CLAHE_DARK_BELOW) / "always", then the live v3 + v4b mix
# (temperatures, straight-face weights, mirror averaging). Accuracy and macro-F1.
# Rule: use a CLAHE mode only if the dark / backlit faces improve AND normal faces are not worse (on BOTH sets).
#
#   python tools\camera\clahe_test.py          (about 10 minutes)
# Output: results\clahe_test.json
# ============================================================

import json
import os
import sys

import cv2
import numpy as np
from tensorflow.keras.models import load_model

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from models.classifier import compiled, light_fix, temper
from tools.datasets.raf_db_checks import fer2013_test
from tools.datasets.raf_db_test import RAF_DIR, live_face, probabilities, read_labels, scores

OUTPUT = os.path.join("results", "clahe_test.json")
MODES = ["off", "dark", "always"]
TOLERANCE = 0.1                     # "not worse" for normal faces (rounding)


def backlit(face):
    """Dark face in front of a bright window: the middle x0.35, the edges brighter."""
    yy, xx = np.mgrid[0:48, 0:48]
    distance = np.sqrt((xx - 23.5) ** 2 + (yy - 23.5) ** 2) / 34
    gain = 0.35 + 1.2 * np.clip(distance - 0.35, 0, 1)
    return np.clip(face * gain, 0, 255)


CONDITIONS = {
    "normal": lambda f: f,
    "dark x0.5": lambda f: f * 0.5,
    "very dark x0.25": lambda f: f * 0.25,
    "backlit": backlit,
    "dim + flat": lambda f: (f - 128) * 0.5 + 50,
}


def live_mix(runs, faces):
    p3 = temper(probabilities(runs["v3"], faces), config.TEMPERATURES["v3"])
    p4b = temper(probabilities(runs["v4b"], faces), config.TEMPERATURES["v4b"])
    w = config.ENSEMBLE_FRONTAL_WEIGHT_V3
    return w * p3 + (1 - w) * p4b


def main():
    # python tools\camera\clahe_test.py --dark-below 40 : try another limit for the "dark" mode (saved to its own file)
    global OUTPUT
    if "--dark-below" in sys.argv:
        config.CLAHE_DARK_BELOW = int(sys.argv[sys.argv.index("--dark-below") + 1])
        OUTPUT = OUTPUT.replace(".json", f"_{config.CLAHE_DARK_BELOW}.json")
    runs ={m: compiled(load_model(os.path.join(config.MODELS_DIR, config.MODEL_FILES[m]), compile=False))
            for m in ("v3", "v4b")}
    fer_x, fer_y = fer2013_test()
    rows = read_labels("test")
    detector = cv2.FaceDetectorYN_create(config.YUNET_PATH, "", (200, 200), score_threshold=config.YUNET_SCORE_THRESHOLD)
    raf_x = np.array([live_face(detector, cv2.imread(os.path.join(RAF_DIR, "aligned", n)))[0] for n, _ in rows])
    raf_y = np.array([label for _, label in rows])
    report = {"dark_below": config.CLAHE_DARK_BELOW, "results": {}}
    for set_name, faces, truth in (("FER2013", fer_x, fer_y), ("RAF-DB", raf_x, raf_y)):
        report["results"][set_name] = {}
        for condition, change in CONDITIONS.items():
            changed = np.clip(np.array([change(f.astype(np.float32)) for f in faces]), 0, 255).astype(np.uint8)
            row = {}
            for mode in MODES:
                fixed = np.array([light_fix(f, mode) for f in changed])
                s = scores(live_mix(runs, fixed), truth)
                row[mode] = {"accuracy": s["accuracy"], "macro_f1": s["macro_f1"]}
            row["dark_share_pct"] = round(100 * float(np.mean([f.mean() < config.CLAHE_DARK_BELOW for f in changed])), 1)
            report["results"][set_name][condition] = row
            print(set_name, condition, row, flush=True)
    report["decision"] = decide(report["results"])
    print("Decision:", report["decision"])
    with open(OUTPUT, "w") as f:
        json.dump(report, f, indent=2)
    print(f"Saved {OUTPUT}")


def decide(results):
    """The CLAHE mode to use, or "off": darker conditions better on average, normal faces not worse, both sets."""
    good = []
    for mode in ("dark", "always"):
        ok = True
        for rows in results.values():
            for key in ("accuracy", "macro_f1"):
                if rows["normal"][mode][key] < rows["normal"]["off"][key] - TOLERANCE:
                    ok = False
            darker = [c for c in rows if c != "normal"]
            gain = np.mean([rows[c][mode]["macro_f1"] - rows[c]["off"]["macro_f1"] for c in darker])
            ok &= gain > 0
        if ok:
            good.append((float(np.mean([np.mean([rows[c][mode]["macro_f1"] for c in rows if c != "normal"])
                                        for rows in results.values()])), mode))
    return max(good)[1] if good else "off"


if __name__ == "__main__":
    main()
