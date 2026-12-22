# ============================================================
# SMART CLASSROOM - RAF-DB Part 2: v3 + v4b (live) vs v3 + v5, on FER+ test AND RAF-DB test, all sizes and angles
#
# Test faces (memory only):
#   FER2013 test (7,178; FER+ labels on 7,016 + original labels) - from the temporary FER+ data
#   RAF-DB test (3,068, official split) - prepared like the live system (tools/datasets/raf_db_test.py live_face)
# Turned 0 / 15 / 30 / 45 deg (tools/models/pose_warp.py) and seen at 20 / 24 / 28 / 32 / 36 / 48 px, like tools/v4b_compare.py.
# Mix = the live rule: each model's temperature, then v3 weight 0.3 for straight faces (< 20 deg), 0.1 for turned.
#   v5's temperature is fitted on the VALIDATION faces (FER+ validation + RAF-DB validation), never on the test.
# Rules (from the student):
#   1. v3 + v5 not worse than v3 + v4b for surprise, disgust and fear F1 (straight 48 px and mean of all rows,
#      FER+ test and RAF-DB test)
#   2. mean macro-F1 over all sizes and angles not more than 0.5 point lower on FER+ or on RAF-DB
#   -> only then may v5 be suggested; the switch is the student's decision.
#
#   python tools\models\v5_compare.py          (about 20-30 minutes)
# Output: results\model_v5\comparison.json + comparison.md
# ============================================================

import json
import os
import sys

import cv2
import numpy as np
from sklearn.metrics import f1_score
from tensorflow.keras.models import load_model

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from models.classifier import compiled, temper
from tools.datasets.prepare_ferplus import DATA
from tools.datasets.prepare_raf_db import RAF_DATA
from tools.datasets.raf_db_test import LABELS, RAF_DIR, live_face, probabilities, read_labels
from tools.models.v4b_compare import seen_at, turned

SIZES = [20, 24, 28, 32, 36, 48]
ANGLES = [0, 15, 30, 45]
WEAK = ["surprise", "disgust", "fear"]
ALLOWED_DROP = 0.5
OUT = os.path.join(config.BASE_DIR, "results", "model_v5")
SETS = [("ferplus", "FER2013 test, FER+ labels"), ("original", "FER2013 test, original labels"), ("raf", "RAF-DB test")]


def fit_temperature(prob, truth):
    """The T (0.40-2.00) with the lowest negative log-likelihood on the validation faces."""
    best = min((-np.mean(np.log(np.clip(temper(prob, t)[np.arange(len(truth)), truth], 1e-12, 1))), t)
               for t in np.round(np.arange(0.40, 2.001, 0.01), 2))
    return float(best[1])


def scores(prob, truth):
    predicted = prob.argmax(axis=1)
    per = f1_score(truth, predicted, average=None, labels=range(7))
    return {"accuracy": round(100 * float(np.mean(predicted == truth)), 1),
            "macro_f1": round(100 * float(per.mean()), 1),
            "per_emotion_f1": {LABELS[i]: round(100 * float(v), 1) for i, v in enumerate(per)}}


def main():
    fer, raf_val = np.load(DATA), np.load(RAF_DATA)
    fer = {k: fer[k] for k in fer.files}                               # read once (NpzFile re-reads on every access)
    raf_val = {k: raf_val[k] for k in raf_val.files}
    runs = {name: compiled(load_model(os.path.join(config.MODELS_DIR, file), compile=False))
            for name, file in (("v3", config.MODEL_FILES["v3"]), ("v4b", config.MODEL_FILES["v4b"]),
                               ("v5", "emotion_model_v5_best.keras"))}

    # v5's temperature on the validation faces (never the test)
    usable = fer["val_usable"]
    val_faces = np.concatenate([fer["val_x"][usable], raf_val["val_x"]])
    val_truth = np.concatenate([fer["val_soft"][usable].argmax(axis=1), raf_val["val_label"]])
    temps = {"v3": config.TEMPERATURES["v3"], "v4b": config.TEMPERATURES["v4b"],
             "v5": fit_temperature(probabilities(runs["v5"], val_faces), val_truth)}
    print("Temperatures:", temps, flush=True)

    # RAF-DB test, prepared like the live system
    rows = read_labels("test")
    detector = cv2.FaceDetectorYN_create(config.YUNET_PATH, "", (200, 200), score_threshold=config.YUNET_SCORE_THRESHOLD)
    raf_x = np.array([live_face(detector, cv2.imread(os.path.join(RAF_DIR, "aligned", n)))[0] for n, _ in rows])
    raf_y = np.array([label for _, label in rows])

    plus = fer["test_usable"]
    truths = {"ferplus": fer["test_soft"].argmax(axis=1)[plus], "original": fer["test_label"], "raf": raf_y}
    report = {"temperatures": temps, "ensemble_weights": {"frontal_v3": config.ENSEMBLE_FRONTAL_WEIGHT_V3,
              "side_v3": config.ENSEMBLE_SIDE_WEIGHT_V3, "frontal_below_deg": config.ENSEMBLE_FRONTAL_YAW}, "rows": []}
    for angle in ANGLES:
        fer_turned, raf_turned = turned(fer["test_x"], angle, seed=2 + angle), turned(raf_x, angle, seed=7 + angle)
        w = config.ENSEMBLE_FRONTAL_WEIGHT_V3 if angle < config.ENSEMBLE_FRONTAL_YAW else config.ENSEMBLE_SIDE_WEIGHT_V3
        for size in SIZES:
            row = {"angle": angle, "size": size}
            for data_name, faces in (("fer", seen_at(fer_turned, size)), ("raf", seen_at(raf_turned, size))):
                p = {m: temper(probabilities(run, faces), temps[m]) for m, run in runs.items()}
                p["v3+v4b"] = w * p["v3"] + (1 - w) * p["v4b"]
                p["v3+v5"] = w * p["v3"] + (1 - w) * p["v5"]
                for model in ("v4b", "v5", "v3+v4b", "v3+v5"):
                    if data_name == "fer":
                        row.setdefault("ferplus", {})[model] = scores(p[model][plus], truths["ferplus"])
                        row.setdefault("original", {})[model] = scores(p[model], truths["original"])
                    else:
                        row.setdefault("raf", {})[model] = scores(p[model], truths["raf"])
            report["rows"].append(row)
            print(f"{angle:2} deg {size:2} px | " + " | ".join(
                f"{s}: {row[s]['v3+v4b']['macro_f1']} -> {row[s]['v3+v5']['macro_f1']}" for s, _ in SETS), flush=True)

    report["checks"] = checks(report)
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "comparison.json"), "w") as f:
        json.dump(report, f, indent=2)
    write_markdown(report)
    print("Passed all rules:", report["checks"]["passed"])


def mean(report, data_set, model, key="macro_f1", emotion=None):
    values = [(r[data_set][model]["per_emotion_f1"][emotion] if emotion else r[data_set][model][key]) for r in report["rows"]]
    return round(float(np.mean(values)), 2)


def checks(report):
    straight = next(r for r in report["rows"] if r["angle"] == 0 and r["size"] == 48)
    result = {"weak_emotions": [], "overall": [], "passed": True}
    for data_set in ("ferplus", "raf"):
        for emotion in WEAK:
            for where, old, new in (("straight 48 px", straight[data_set]["v3+v4b"]["per_emotion_f1"][emotion],
                                     straight[data_set]["v3+v5"]["per_emotion_f1"][emotion]),
                                    ("mean of all rows", mean(report, data_set, "v3+v4b", emotion=emotion),
                                     mean(report, data_set, "v3+v5", emotion=emotion))):
                ok = new >= old
                result["weak_emotions"].append({"set": data_set, "emotion": emotion, "where": where,
                                                "v3+v4b": old, "v3+v5": new, "ok": ok})
                result["passed"] &= ok
        old, new = mean(report, data_set, "v3+v4b"), mean(report, data_set, "v3+v5")
        ok = new >= old - ALLOWED_DROP
        result["overall"].append({"set": data_set, "v3+v4b": old, "v3+v5": new, "ok": ok})
        result["passed"] &= ok
    return result


def write_markdown(report):
    lines = ["# v3 + v4b (live) vs v3 + v5 – FER+ test and RAF-DB test (RAF-DB Part 2)", "",
             "Made by `tools/models/v5_compare.py`. Faces turned (simulated) and made small (simulated), mirror averaging on, "
             f"each model's temperature (v5: {report['temperatures']['v5']}, fitted on validation faces), v3 weight "
             f"{report['ensemble_weights']['frontal_v3']} for straight / {report['ensemble_weights']['side_v3']} for "
             "turned faces. RAF-DB faces prepared like the live system (YuNet crop, eyes level). Cells: accuracy / macro-F1.", ""]
    for data_set, title in SETS:
        lines += [f"## {title}", ""]
        for angle in ANGLES:
            lines += [f"**{'Straight' if angle == 0 else f'{angle}° head turn'}**", "",
                      "| Size | v3 + v4b | v3 + v5 | v4b alone | v5 alone |", "|---|---|---|---|---|"]
            for r in [r for r in report["rows"] if r["angle"] == angle]:
                lines.append(f"| {r['size']} px | " + " | ".join(
                    f"{r[data_set][m]['accuracy']}% / {r[data_set][m]['macro_f1']}%" for m in ("v3+v4b", "v3+v5", "v4b", "v5")) + " |")
            lines.append("")
    straight = next(r for r in report["rows"] if r["angle"] == 0 and r["size"] == 48)
    lines += ["## F1 per emotion (straight, 48 px)", "",
              "| Emotion | FER+ v3 + v4b | FER+ v3 + v5 | RAF-DB v3 + v4b | RAF-DB v3 + v5 | original v3 + v4b | original v3 + v5 |",
              "|---|---|---|---|---|---|---|"]
    for e in LABELS:
        lines.append(f"| {e} | " + " | ".join(f"{straight[s][m]['per_emotion_f1'][e]}%" for s in ("ferplus", "raf", "original")
                                               for m in ("v3+v4b", "v3+v5")) + " |")
    lines += ["", "## F1 per emotion (mean of all sizes and angles)", "",
              "| Emotion | FER+ v3 + v4b | FER+ v3 + v5 | RAF-DB v3 + v4b | RAF-DB v3 + v5 |", "|---|---|---|---|---|"]
    for e in LABELS:
        lines.append(f"| {e} | " + " | ".join(f"{mean(report, s, m, emotion=e)}%" for s in ("ferplus", "raf")
                                               for m in ("v3+v4b", "v3+v5")) + " |")
    c = report["checks"]
    lines += ["", "## Rules", "", "| Rule | Set | Where | v3 + v4b | v3 + v5 | OK? |", "|---|---|---|---|---|---|"]
    lines += [f"| {x['emotion']} F1 not lower | {x['set']} | {x['where']} | {x['v3+v4b']}% | {x['v3+v5']}% | "
              f"{'yes' if x['ok'] else '**no**'} |" for x in c["weak_emotions"]]
    lines += [f"| mean macro-F1 at most {ALLOWED_DROP} lower | {x['set']} | all sizes and angles | {x['v3+v4b']}% | "
              f"{x['v3+v5']}% | {'yes' if x['ok'] else '**no**'} |" for x in c["overall"]]
    lines += ["", f"**All rules passed: {'yes' if c['passed'] else 'no'}.** The live system is switched only after the "
              "student says yes.", ""]
    with open(os.path.join(OUT, "comparison.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
