# ============================================================
# SMART CLASSROOM - Model upgrade Step 0: BASELINE of the CURRENT live model on KDEF (no training)
#
# The live mix exactly as models/classifier.py: v3 + v4b, mirror averaging, each model's temperature
# (config.TEMPERATURES), v3 weight from the head turn measured from YuNet's 5 face points
# (0.3 when the face is straight, 0.1 when turned).
# Faces: KDEF TEST people only (tools/datasets/prepare_kdef.py, split by person) - straight (S) and 45 deg (HL + HR)
# reported separately. v3 alone and v4b alone are shown too, for reference.
#
#   python tools\datasets\kdef_baseline.py          (about 1 minute)
# Output: results\model_v4c\kdef_baseline.json + kdef_baseline.md (numbers only)
# ============================================================

import json
import os
import sys

import numpy as np
from tensorflow.keras.models import load_model

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from models.classifier import compiled
from tools.datasets.prepare_kdef import KDEF_DATA, OUT
from tools.datasets.raf_db_test import LABELS, all_models, scores

MODELS = ["v3+v4b", "v3", "v4b"]
WATCH = [("fear", "sad"), ("fear", "surprise"), ("disgust", "angry"), ("disgust", "sad"), ("angry", "sad"),
         ("sad", "neutral")]


def main_confusions(matrix, top=6):
    """The biggest 'true -> predicted' mistakes, as % of that true emotion."""
    m = np.array(matrix, float)
    share = 100 * m / m.sum(axis=1, keepdims=True)
    pairs = [(share[i, j], LABELS[i], LABELS[j], int(m[i, j])) for i in range(7) for j in range(7) if i != j]
    return [{"true": t, "predicted": p, "percent": round(s, 1), "faces": n} for s, t, p, n in sorted(pairs, reverse=True)[:top]]


def main():
    data = np.load(KDEF_DATA)
    test = data["part"] == "test"
    faces, truth, angle = data["x"][test], data["label"][test], data["angle"][test]
    yaws = [None if np.isnan(y) else float(y) for y in data["yaw"][test]]
    runs = {name: compiled(load_model(os.path.join(config.MODELS_DIR, config.MODEL_FILES[name]), compile=False))
            for name in ("v3", "v4b")}
    p = all_models(runs, faces, yaws)

    report = {"test_people": 14, "temperatures": {m: config.TEMPERATURES[m] for m in ("v3", "v4b")}, "groups": {}}
    for group, mask in (("straight", angle == "S"), ("45 deg", angle != "S"), ("all", np.ones(len(angle), bool))):
        g = {m: scores(p[m][mask], truth[mask], details=True) for m in MODELS}
        measured = np.abs([y for y, k in zip(yaws, mask) if k and y is not None])
        g["faces"] = int(mask.sum())
        g["measured_yaw"] = {"median": round(float(np.median(measured)), 1),
                             "over_45": int((measured > config.SIDE_FACE_YAW).sum()),
                             "below_20": int((measured < config.ENSEMBLE_FRONTAL_YAW).sum())}
        g["main_confusions"] = main_confusions(g["v3+v4b"]["confusion"])
        c = np.array(g["v3+v4b"]["confusion"], float)
        g["watched"] = [{"true": t, "predicted": q, "percent": round(100 * c[LABELS.index(t), LABELS.index(q)]
                                                                     / c[LABELS.index(t)].sum(), 1)} for t, q in WATCH]
        report["groups"][group] = g
        print(f"{group}: {g['faces']} faces | " + " | ".join(f"{m} acc {g[m]['accuracy']} F1 {g[m]['macro_f1']}"
                                                             for m in MODELS), flush=True)

    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "kdef_baseline.json"), "w") as f:
        json.dump(report, f, indent=2)
    write_markdown(report)


def write_markdown(report):
    lines = ["# Baseline: current live model (v3 + v4b) on the KDEF test people", "",
             "Made by `tools/datasets/kdef_baseline.py`. 14 test people (7 women, 7 men) never used for training. Live rules: "
             f"mirror averaging, temperatures v3 {report['temperatures']['v3']} / v4b {report['temperatures']['v4b']}, "
             "v3 weight from the measured head turn. Numbers only.", ""]
    for group, g in report["groups"].items():
        lines += [f"## {group.capitalize()} ({g['faces']} faces; measured head turn median {g['measured_yaw']['median']}°, "
                  f"{g['measured_yaw']['over_45']} over 45°)", "",
                  "| Model | Accuracy | Macro-F1 | " + " | ".join(LABELS) + " |", "|---|---|---|" + "---|" * 7]
        for m in MODELS:
            lines.append(f"| {m} | {g[m]['accuracy']}% | {g[m]['macro_f1']}% | "
                         + " | ".join(f"{g[m]['per_emotion_f1'][e]}" for e in LABELS) + " |")
        lines += ["", "Confusion matrix v3 + v4b (rows = true, columns = predicted):", "",
                  "| true \\ predicted | " + " | ".join(LABELS) + " |", "|---|" + "---|" * 7]
        lines += [f"| {LABELS[i]} | " + " | ".join(str(v) for v in row) + " |"
                  for i, row in enumerate(g["v3+v4b"]["confusion"])]
        lines += ["", "Biggest mistakes: " + "; ".join(f"{x['true']} -> {x['predicted']} {x['percent']}%"
                                                     for x in g["main_confusions"]),
                  "", "Asked about: " + "; ".join(f"{x['true']} -> {x['predicted']} {x['percent']}%" for x in g["watched"]),
                  ""]
    with open(os.path.join(OUT, "kdef_baseline.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
