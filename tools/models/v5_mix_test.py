# ============================================================
# SMART CLASSROOM - RAF-DB last test (no training): a 3-model mix v3 + v4b + v5
#
# Mix (models/classifier.py with V5_MIX_WEIGHT > 0): v3 keeps its head-turn weight (0.3 straight / 0.1 turned),
#   v5 gets the weight u, v4b the rest. Each model's temperature first (v5: 0.74, fitted on validation).
# 1. u is chosen on VALIDATION faces only (FER+ validation + the 10% RAF-DB validation part), turned 0-45 deg and
#    made 20-48 px: the u with the best RAF-DB validation macro-F1 whose FER+ validation macro-F1 is at most
#    0.5 point lower than u = 0. Test sets are never used to choose u.
# 2. Test (all sizes and angles, accuracy and macro-F1): v3 + v4b (live) vs v3 + v4b + v5 with that u.
# 3. Student's rules - use it ONLY if:
#      a) FER+ accuracy, straight 48 px faces, stays >= 80.0%
#      b) FER+ mean macro-F1 (all sizes and angles) at most 0.5 point lower
#      c) RAF-DB mean macro-F1 better
#    and 25 faces still run at >= 6 FPS in the real engine (CNN every 4 frames, as live).
# The live system is NOT switched here (V5_MIX_WEIGHT stays 0.0 in config.py until the student says yes).
#
#   python tools\models\v5_mix_test.py          (about 30 minutes)
# Output: results\model_v5\three_model_mix.json + .md
# ============================================================

import json
import os
import sys
from unittest import mock

import cv2
import numpy as np
from tensorflow.keras.models import load_model

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from models.classifier import compiled, temper
from tools.datasets.prepare_ferplus import DATA
from tools.datasets.prepare_raf_db import RAF_DATA
from tools.datasets.raf_db_test import RAF_DIR, live_face, probabilities, read_labels
from tools.models.v4b_compare import seen_at, turned
from tools.models.v5_compare import ANGLES, SIZES, scores

WEIGHTS = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6]
VAL_SIZES = [20, 28, 36, 48]
ALLOWED_DROP = 0.5
MIN_STRAIGHT_ACCURACY = 80.0
OUT = os.path.join(config.BASE_DIR, "results", "model_v5")


def v3_weight_for(angle):
    return config.ENSEMBLE_FRONTAL_WEIGHT_V3 if angle < config.ENSEMBLE_FRONTAL_YAW else config.ENSEMBLE_SIDE_WEIGHT_V3


def tempered(runs, faces):
    return {m: temper(probabilities(run, faces), config.TEMPERATURES[m]) for m, run in runs.items()}


def mixed(p, angle, u):
    w = v3_weight_for(angle)
    return w * p["v3"] + (1 - w - u) * p["v4b"] + u * p["v5"]


def choose_weight(runs, fer, raf):
    """u on the validation faces only."""
    usable = fer["val_usable"]
    sets = {"ferplus": (fer["val_x"][usable], fer["val_soft"][usable].argmax(axis=1)),
            "raf": (raf["val_x"], raf["val_label"])}
    f1 = {name: {u: [] for u in WEIGHTS} for name in sets}
    for angle in ANGLES:
        for name, (faces, truth) in sets.items():
            rotated = turned(faces, angle, seed=40 + angle)
            for size in VAL_SIZES:
                p = tempered(runs, seen_at(rotated, size))
                for u in WEIGHTS:
                    f1[name][u].append(scores(mixed(p, angle, u), truth)["macro_f1"])
    table = {u: {name: round(float(np.mean(f1[name][u])), 2) for name in sets} for u in WEIGHTS}
    allowed = [u for u in WEIGHTS if table[u]["ferplus"] >= table[0.0]["ferplus"] - ALLOWED_DROP]
    best = max(allowed, key=lambda u: (table[u]["raf"], -u))
    print("Validation (mean macro-F1):", table, "-> u =", best, flush=True)
    return best, table


def fps(u):
    from tools.speed.benchmark_fps import classroom_picture, measure_engine
    with mock.patch.object(config, "V5_MIX_WEIGHT", u):
        result = measure_engine(classroom_picture(25), seconds=12)
    return {"fps": result["fps"]["mean"], "latency_ms": result["latency_ms"]["mean"]}


def main():
    fer = dict(np.load(DATA))
    raf = dict(np.load(RAF_DATA))
    runs = {"v3": compiled(load_model(os.path.join(config.MODELS_DIR, config.MODEL_FILES["v3"]), compile=False)),
            "v4b": compiled(load_model(os.path.join(config.MODELS_DIR, config.MODEL_FILES["v4b"]), compile=False)),
            "v5": compiled(load_model(config.V5_MODEL_PATH, compile=False))}
    u, validation = choose_weight(runs, fer, raf)

    rows_raf = read_labels("test")
    detector = cv2.FaceDetectorYN_create(config.YUNET_PATH, "", (200, 200), score_threshold=config.YUNET_SCORE_THRESHOLD)
    raf_x = np.array([live_face(detector, cv2.imread(os.path.join(RAF_DIR, "aligned", n)))[0] for n, _ in rows_raf])
    raf_y = np.array([label for _, label in rows_raf])
    plus = fer["test_usable"]
    plus_y = fer["test_soft"].argmax(axis=1)[plus]

    report = {"v5_weight": u, "validation": {str(k): v for k, v in validation.items()}, "rows": []}
    for angle in ANGLES:
        fer_turned, raf_turned = turned(fer["test_x"], angle, seed=2 + angle), turned(raf_x, angle, seed=7 + angle)
        for size in SIZES:
            row = {"angle": angle, "size": size}
            pf, pr = tempered(runs, seen_at(fer_turned, size)), tempered(runs, seen_at(raf_turned, size))
            for name, weight in (("v3+v4b", 0.0), ("v3+v4b+v5", u)):
                row.setdefault("ferplus", {})[name] = scores(mixed(pf, angle, weight)[plus], plus_y)
                row.setdefault("original", {})[name] = scores(mixed(pf, angle, weight), fer["test_label"])
                row.setdefault("raf", {})[name] = scores(mixed(pr, angle, weight), raf_y)
            report["rows"].append(row)
            print(f"{angle:2} deg {size:2} px | " + " | ".join(
                f"{s}: {row[s]['v3+v4b']['accuracy']}/{row[s]['v3+v4b']['macro_f1']} -> "
                f"{row[s]['v3+v4b+v5']['accuracy']}/{row[s]['v3+v4b+v5']['macro_f1']}" for s in ("ferplus", "raf")), flush=True)

    report["speed"] = {"v3+v4b": fps(0.0), "v3+v4b+v5": fps(u) if u > 0 else None}
    print("Speed:", report["speed"], flush=True)
    report["checks"] = checks(report)
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "three_model_mix.json"), "w") as f:
        json.dump(report, f, indent=2)
    write_markdown(report)
    print("All rules passed:", report["checks"]["passed"])


def mean(report, data_set, model, key="macro_f1"):
    return round(float(np.mean([r[data_set][model][key] for r in report["rows"]])), 2)


def checks(report):
    straight = next(r for r in report["rows"] if r["angle"] == 0 and r["size"] == 48)
    new = "v3+v4b+v5"
    c = {"straight_ferplus_accuracy": straight["ferplus"][new]["accuracy"],
         "ferplus_mean_f1": (mean(report, "ferplus", "v3+v4b"), mean(report, "ferplus", new)),
         "raf_mean_f1": (mean(report, "raf", "v3+v4b"), mean(report, "raf", new)),
         "fps": report["speed"][new]["fps"] if report["speed"][new] else None}
    c["a_ok"] = report["v5_weight"] > 0 and c["straight_ferplus_accuracy"] >= MIN_STRAIGHT_ACCURACY
    c["b_ok"] = c["ferplus_mean_f1"][1] >= c["ferplus_mean_f1"][0] - ALLOWED_DROP
    c["c_ok"] = c["raf_mean_f1"][1] > c["raf_mean_f1"][0]
    c["fps_ok"] = c["fps"] is not None and c["fps"] >= 6
    c["passed"] = c["a_ok"] and c["b_ok"] and c["c_ok"] and c["fps_ok"]
    return c


def write_markdown(r):
    u, c = r["v5_weight"], r["checks"]
    lines = ["# 3-model mix v3 + v4b + v5 (RAF-DB last test, no training)", "",
             "Made by `tools/models/v5_mix_test.py`. v3 keeps its head-turn weight "
             f"({config.ENSEMBLE_FRONTAL_WEIGHT_V3} straight / {config.ENSEMBLE_SIDE_WEIGHT_V3} turned), v5 gets "
             f"**u = {u}** (chosen on validation faces only), v4b the rest; temperatures on, mirror averaging on. "
             "Faces turned and made small by simulation. Cells: accuracy / macro-F1.", "",
             "## Choosing u (validation faces, mean macro-F1 over 4 angles × 4 sizes)", "",
             "| u (v5 weight) | FER+ validation | RAF-DB validation |", "|---|---|---|"]
    lines += [f"| {k} | {v['ferplus']}% | {v['raf']}% |" for k, v in r["validation"].items()]
    for data_set, title in (("ferplus", "FER2013 test, FER+ labels"), ("original", "FER2013 test, original labels"),
                            ("raf", "RAF-DB test")):
        lines += ["", f"## {title}", "", "| Angle | Size | v3 + v4b (live) | v3 + v4b + v5 |", "|---|---|---|---|"]
        lines += [f"| {x['angle']}° | {x['size']} px | {x[data_set]['v3+v4b']['accuracy']}% / {x[data_set]['v3+v4b']['macro_f1']}% "
                  f"| {x[data_set]['v3+v4b+v5']['accuracy']}% / {x[data_set]['v3+v4b+v5']['macro_f1']}% |" for x in r["rows"]]
        lines.append(f"| **mean** | all | {mean(r, data_set, 'v3+v4b', 'accuracy')}% / {mean(r, data_set, 'v3+v4b')}% | "
                     f"{mean(r, data_set, 'v3+v4b+v5', 'accuracy')}% / {mean(r, data_set, 'v3+v4b+v5')}% |")
    s = r["speed"]
    lines += ["", "## Speed (real engine, 25 faces, CNN every 4 frames)", "",
              f"- v3 + v4b: {s['v3+v4b']['fps']} FPS, latency {s['v3+v4b']['latency_ms']} ms"]
    if s["v3+v4b+v5"]:
        lines.append(f"- v3 + v4b + v5: {s['v3+v4b+v5']['fps']} FPS, latency {s['v3+v4b+v5']['latency_ms']} ms")
    yes = lambda ok: "yes" if ok else "**no**"
    lines += ["", "## Rules", "", "| Rule | Result | OK? |", "|---|---|---|",
              f"| FER+ accuracy, straight 48 px ≥ {MIN_STRAIGHT_ACCURACY}% | {c['straight_ferplus_accuracy']}% | {yes(c['a_ok'])} |",
              f"| FER+ mean macro-F1 at most {ALLOWED_DROP} lower | {c['ferplus_mean_f1'][0]}% → {c['ferplus_mean_f1'][1]}% | {yes(c['b_ok'])} |",
              f"| RAF-DB mean macro-F1 better | {c['raf_mean_f1'][0]}% → {c['raf_mean_f1'][1]}% | {yes(c['c_ok'])} |",
              f"| 25 faces ≥ 6 FPS | {c['fps']} FPS | {yes(c['fps_ok'])} |", "",
              f"**All rules passed: {'yes' if c['passed'] else 'no'}.** `V5_MIX_WEIGHT` stays 0.0 (off) until the "
              "student says yes.", ""]
    with open(os.path.join(OUT, "three_model_mix.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
