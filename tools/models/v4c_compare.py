# ============================================================
# SMART CLASSROOM - Model upgrade Steps 2 + 3: compare the new models with the live mix (numbers only)
#
# Options:
#   a) v3 + v4b      the live mix (reference)
#   b) v3 + v4c      same head-turn weights as live (straight 0.3 / 0.7, turned 0.1 / 0.9)
#   c) v4c alone
#   d) the best of a-c + a per-emotion bias (Step 1 method, tuned on VALIDATION only, "safe")
#   (Step 3, when its file exists: v3 + v6-arch and v6-arch alone)
# Temperatures of the new models are fitted on VALIDATION faces (FER+ val + RAF-DB val + KDEF val), never test.
# "Best" = highest validation goal (mean of FER+ and KDEF validation macro-F1, as in Step 1) - not a test number.
# Test sets: FER+ test straight 48 px (the 80% rule), RAF-DB test, KDEF test straight / 45 deg (real photos),
#   FER+ and RAF-DB turned 45 deg (simulated) and at 20 px. Mirror averaging on, as live.
# Speed: the CNN part for 25 faces (mirror on) for every option, in turns, below-normal priority.
#
#   python tools\models\v4c_compare.py          (about 15 minutes)
# Output: results\model_v4c\comparison.json (+ the tables in comparison.md, written by tools\models\v4c_report.py)
# ============================================================

import json
import os
import sys
import time

import cv2
import numpy as np
from tensorflow.keras.models import load_model

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from models.classifier import EmotionClassifier, compiled, temper
from tools.datasets.prepare_ferplus import DATA
from tools.datasets.prepare_kdef import KDEF_DATA, OUT
from tools.datasets.prepare_raf_db import RAF_DATA
from tools.datasets.raf_db_test import LABELS, RAF_DIR, live_face, probabilities, read_labels
from tools.models.step1_calibration import BIAS_GRID, FIXED_CLASS, accuracy, macro_f1, report, straight_by_yaw
from tools.models.v4b_compare import seen_at, turned
from tools.models.v5_compare import fit_temperature

NEW_FILES = {"v4c": "emotion_model_v4c_best.keras", "v6": "emotion_model_v6arch_best.keras"}
LIVE_W = (config.ENSEMBLE_FRONTAL_WEIGHT_V3, config.ENSEMBLE_SIDE_WEIGHT_V3)


def mix(p, option, straight, bias=None):
    """option: 'v3+X' (live head-turn weights) or 'X' (one model alone); p = tempered probabilities per model."""
    if "+" in option:
        a, b = option.split("+")
        w = np.where(straight, LIVE_W[0], LIVE_W[1])[:, None]
        out = w * p[a] + (1 - w) * p[b]
    else:
        out = p[option]
    if bias is not None:
        out = out * np.exp(np.asarray(bias))[None, :]
        out = out / out.sum(axis=1, keepdims=True)
    return out


def goal(val, option, bias=None):
    fer = (macro_f1(mix(val["fer_0"]["p"], option, val["fer_0"]["straight"], bias), val["fer_0"]["truth"])
           + macro_f1(mix(val["fer_45"]["p"], option, val["fer_45"]["straight"], bias), val["fer_45"]["truth"])) / 2
    kdef = macro_f1(mix(val["kdef"]["p"], option, val["kdef"]["straight"], bias), val["kdef"]["truth"])
    return (fer + kdef) / 2


def tune_bias_safe(val, option, passes=3):
    """Step 1 method: coordinate search on validation; a change only counts if FER+ val straight accuracy
    does not go below this option's own accuracy without bias."""
    s = val["fer_0"]
    floor = accuracy(mix(s["p"], option, s["straight"]), s["truth"])
    bias, best = np.zeros(7), goal(val, option)
    for _ in range(passes):
        changed = False
        for c in range(7):
            if c == FIXED_CLASS:
                continue
            for value in BIAS_GRID:
                trial = bias.copy()
                trial[c] = value
                if accuracy(mix(s["p"], option, s["straight"], trial), s["truth"]) < floor - 1e-9:
                    continue
                g = goal(val, option, trial)
                if g > best + 1e-6:
                    best, bias, changed = g, trial, True
        if not changed:
            break
    return [round(float(b), 2) for b in bias]


def cnn_ms(runs, options, faces=25, rounds=5, calls=10):
    """CNN time for 25 faces (mirror on) per option, measured in turns. Random input (no picture)."""
    batch = np.random.default_rng(0).random((faces, 48, 48, 1)).astype(np.float32)
    needed = {o: o.split("+") for o in options}
    for m in runs.values():
        for _ in range(3):
            EmotionClassifier.run(m, batch, True)
    times = {o: [] for o in options}
    for _ in range(rounds):
        for o in options:
            for _ in range(calls):
                start = time.perf_counter()
                for name in needed[o]:
                    EmotionClassifier.run(runs[name], batch, True)
                times[o].append((time.perf_counter() - start) * 1000)
    return {o: {"ms_25_faces": round(float(np.median(t)), 1), "ms_per_face": round(float(np.median(t)) / faces, 2),
                "cnn_only_fps_25_faces": round(1000 / float(np.median(t)), 1)} for o, t in times.items()}


def main():
    started = time.time()
    fer, raf_val, kdef = (dict(np.load(p)) for p in (DATA, RAF_DATA, KDEF_DATA))
    new = [k for k, f in NEW_FILES.items() if os.path.exists(os.path.join(config.MODELS_DIR, f))]
    files = {"v3": config.MODEL_FILES["v3"], "v4b": config.MODEL_FILES["v4b"], **{k: NEW_FILES[k] for k in new}}
    runs = {k: compiled(load_model(os.path.join(config.MODELS_DIR, f), compile=False)) for k, f in files.items()}
    options = ["v3+v4b"] + [o for k in new for o in (f"v3+{k}", k)]
    print("models:", list(files), "options:", options, flush=True)

    # ---- validation faces: temperatures of the new models + choosing "best" + bias ----
    usable = fer["val_usable"]
    fer_vx, fer_vy = fer["val_x"][usable], fer["val_soft"][usable].argmax(axis=1)
    kv = kdef["part"] == "val"
    raw_val = {"fer_0": (fer_vx, fer_vy, np.ones(len(fer_vy), bool)),
               "fer_45": (turned(fer_vx, 45, seed=101), fer_vy, np.zeros(len(fer_vy), bool)),
               "kdef": (kdef["x"][kv], kdef["label"][kv], np.array(straight_by_yaw(kdef["yaw"][kv]))),
               "raf": (raf_val["val_x"], raf_val["val_label"], np.ones(len(raf_val["val_label"]), bool))}
    raw_p = {s: {m: probabilities(runs[m], x) for m in runs} for s, (x, _, _) in raw_val.items()}
    temps = {"v3": config.TEMPERATURES["v3"], "v4b": config.TEMPERATURES["v4b"]}
    for m in new:
        temps[m] = fit_temperature(np.concatenate([raw_p[s][m] for s in ("fer_0", "raf", "kdef")]),
                                   np.concatenate([raw_val[s][1] for s in ("fer_0", "raf", "kdef")]))
    val = {s: {"p": {m: temper(raw_p[s][m], temps[m]) for m in runs}, "truth": y, "straight": st}
           for s, (_, y, st) in raw_val.items()}
    val_goal = {o: round(goal(val, o), 2) for o in options}
    best = max(options[1:] or options, key=lambda o: val_goal[o])
    bias = tune_bias_safe(val, best)
    print("temperatures:", temps, "| validation goal:", val_goal, "| best:", best, "| bias:", bias, flush=True)

    # ---- test faces (only now) ----
    plus = fer["test_usable"]
    fer_x, fer_y = fer["test_x"][plus], fer["test_soft"].argmax(axis=1)[plus]
    rows = read_labels("test")
    detector = cv2.FaceDetectorYN_create(config.YUNET_PATH, "", (200, 200), score_threshold=config.YUNET_SCORE_THRESHOLD)
    raf_x = np.array([live_face(detector, cv2.imread(os.path.join(RAF_DIR, "aligned", n)))[0] for n, _ in rows])
    raf_y = np.array([label for _, label in rows])
    kt = kdef["part"] == "test"
    ks, kh = kt & (kdef["angle"] == "S"), kt & (kdef["angle"] != "S")
    one, zero = np.ones(len(fer_y), bool), np.zeros(len(fer_y), bool)
    tests = {
        "FER+ straight 48 px": (fer_x, fer_y, one),
        "RAF-DB straight 48 px": (raf_x, raf_y, np.ones(len(raf_y), bool)),
        "KDEF straight": (kdef["x"][ks], kdef["label"][ks], np.array(straight_by_yaw(kdef["yaw"][ks]))),
        "KDEF 45 deg": (kdef["x"][kh], kdef["label"][kh], np.array(straight_by_yaw(kdef["yaw"][kh]))),
        "FER+ 45 deg": (turned(fer_x, 45, seed=47), fer_y, zero),
        "RAF-DB 45 deg": (turned(raf_x, 45, seed=52), raf_y, np.zeros(len(raf_y), bool)),
        "FER+ 20 px": (seen_at(fer_x, 20), fer_y, one),
        "RAF-DB 20 px": (seen_at(raf_x, 20), raf_y, np.ones(len(raf_y), bool)),
    }
    shown = options + [f"{best} + bias"]
    result = {"temperatures": temps, "validation_goal": val_goal, "best_on_validation": best,
              "bias": dict(zip(LABELS, bias)), "options": shown, "tests": {}}
    for t, (x, y, st) in tests.items():
        raw = {m: probabilities(runs[m], x) for m in runs}
        p = {m: temper(raw[m], temps[m]) for m in runs}
        result["tests"][t] = {o: report(mix(p, o, st), y) for o in options}
        result["tests"][t][f"{best} + bias"] = report(mix(p, best, st, bias), y)
        for m in new:                                     # ECE without temperature, to show what the fit did
            result["tests"][t][m]["ece_before_temperature"] = report(raw[m], y)["ece"]
        print(t, " | ".join(f"{o} {result['tests'][t][o]['accuracy']}/{result['tests'][t][o]['macro_f1']}"
                            for o in shown), flush=True)
    result["speed"] = cnn_ms(runs, options)
    result["speed"][f"{best} + bias"] = result["speed"][best]          # the bias is 7 multiplications
    result["minutes"] = round((time.time() - started) / 60, 1)
    with open(os.path.join(OUT, "comparison.json"), "w") as f:
        json.dump(result, f, indent=2)
    print("speed:", result["speed"])


if __name__ == "__main__":
    main()
