# ============================================================
# SMART CLASSROOM - Final upgrade Part 2: v3 vs v4 vs v4b vs ensembles at every face SIZE and head TURN
#
# FER2013 test faces (public data, memory only): turned 0 / 15 / 30 / 45 deg (tools/models/pose_warp.py), then seen at
# 20 / 24 / 28 / 32 / 36 / 48 px (made small and enlarged to 48 again, like a far face cut from the camera picture).
# Models (mirror averaging on, as live):
#   v3, v4, v4b alone
#   ensemble_pose  = the current live rule: v3 + v4 with the frontal / side weights from config.py
#   far_mix        = v3 + v4b, the v3 weight chosen on v3's VALIDATION faces made 20-35 px (never on the test)
# Labels: FER+ (the truth chosen in Step G) and original FER2013.
# Decision (FER+ labels, macro-F1; "equal" = at most 0.3 points lower):
#   a) v4b equal or better than v4 at ALL sizes and ALL angles  -> v4b can replace v4 everywhere (v4 file kept)
#   b) otherwise: far faces (20-35 px) use the better of v4b / far_mix, ONLY if it beats ensemble_pose at 20-32 px
#
#   python tools\models\v4b_compare.py          (about 40 minutes)
# Output: results\model_v4b\size_pose_comparison.json + .md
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
from models.classifier import compiled, EmotionClassifier
from tools.models.pose_warp import yaw_warp
from tools.datasets.prepare_ferplus import DATA

SIZES = [20, 24, 28, 32, 36, 48]
ANGLES = [0, 15, 30, 45]
EQUAL = 0.3
MODELS = ["v3", "v4", "v4b", "ensemble_pose", "ensemble_pose_b", "far_mix"]
# ensemble_pose_b = v3 + v4b with the SAME frontal / side weights as the live v3 + v4 rule (v4b in place of v4)
SHOWN = [("ensemble_pose", "v3 + v4 (current)"), ("v4b", "v4b alone"), ("ensemble_pose_b", "v3 + v4b")]
OUT = os.path.join("results", "model_v4b")


def seen_at(faces, size):
    if size == 48:
        return faces
    return np.array([cv2.resize(cv2.resize(f, (size, size), interpolation=cv2.INTER_AREA), (48, 48)) for f in faces])


def turned(faces, angle, seed):
    if angle == 0:
        return faces
    signs = np.random.default_rng(seed).choice([-1, 1], len(faces))
    return np.array([yaw_warp(f, s * angle) for f, s in zip(faces, signs)])


def probabilities(run, faces):
    batch = (faces.astype(np.float32) / 255.0)[..., None]
    return np.concatenate([EmotionClassifier.run(run, batch[i:i + 512], True) for i in range(0, len(batch), 512)])


def scores(prob, truth):
    predicted = prob.argmax(axis=1)
    return {"accuracy": round(100 * float(np.mean(predicted == truth)), 1),
            "macro_f1": round(100 * f1_score(truth, predicted, average="macro"), 1)}


def main():
    data = np.load(DATA)
    runs = {name: compiled(load_model(os.path.join(config.MODELS_DIR, config.MODEL_FILES[name]), compile=False))
            for name in ("v3", "v4", "v4b")}

    # far_mix weight on the VALIDATION faces made 20-35 px and turned 0-45 deg (FER+ labels)
    keep = data["val_usable"]
    rng = np.random.default_rng(5)
    val = []
    for face in data["val_x"][keep]:
        face = yaw_warp(face, rng.choice([-1, 1]) * rng.uniform(0, 45))
        size = int(rng.integers(20, 36))
        val.append(cv2.resize(cv2.resize(face, (size, size), interpolation=cv2.INTER_AREA), (48, 48)))
    val, val_y = np.array(val), data["val_soft"][keep].argmax(axis=1)
    p3, p4b = probabilities(runs["v3"], val), probabilities(runs["v4b"], val)
    far_w = max((f1_score(val_y, (w * p3 + (1 - w) * p4b).argmax(axis=1), average="macro"), -w, w)
                for w in np.round(np.arange(0, 1.01, 0.1), 1))[2]
    print(f"far_mix (validation, 20-35 px): {far_w} x v3 + {1 - far_w:.1f} x v4b")

    test_x, test_y = data["test_x"], data["test_label"]
    plus = data["test_usable"]
    plus_y = data["test_soft"].argmax(axis=1)
    report = {"far_mix_v3_weight": float(far_w), "ensemble_weights": {"frontal_v3": config.ENSEMBLE_FRONTAL_WEIGHT_V3,
              "side_v3": config.ENSEMBLE_SIDE_WEIGHT_V3}, "rows": []}
    for angle in ANGLES:
        rotated = turned(test_x, angle, seed=2 + angle)
        for size in SIZES:
            faces = seen_at(rotated, size)
            p = {name: probabilities(run, faces) for name, run in runs.items()}
            w = config.ENSEMBLE_FRONTAL_WEIGHT_V3 if angle < config.ENSEMBLE_FRONTAL_YAW else config.ENSEMBLE_SIDE_WEIGHT_V3
            p["ensemble_pose"] = w * p["v3"] + (1 - w) * p["v4"]
            p["ensemble_pose_b"] = w * p["v3"] + (1 - w) * p["v4b"]
            p["far_mix"] = far_w * p["v3"] + (1 - far_w) * p["v4b"]
            row = {"angle": angle, "size": size}
            for name in MODELS:
                row[name] = {"original": scores(p[name], test_y), "ferplus": scores(p[name][plus], plus_y[plus])}
            report["rows"].append(row)
            print(f"{angle:2} deg {size:2} px | " + " | ".join(
                f"{n} {row[n]['ferplus']['macro_f1']}" for n in MODELS), flush=True)

    # Decision (FER+ macro-F1)
    def f1(row, name):
        return row[name]["ferplus"]["macro_f1"]
    worse = [(r["angle"], r["size"], f1(r, "v4b") - f1(r, "v4")) for r in report["rows"] if f1(r, "v4b") < f1(r, "v4") - EQUAL]
    report["v4b_worse_than_v4_at"] = worse
    small = [r for r in report["rows"] if 20 <= r["size"] <= 32]
    means = {name: round(float(np.mean([f1(r, name) for r in small])), 2)
             for name in ("ensemble_pose", "v4b", "ensemble_pose_b", "far_mix")}
    report["mean_ferplus_f1_20_32px"] = means
    report["v3_v4b_worse_than_v3_v4_at"] = [(r["angle"], r["size"], round(f1(r, "ensemble_pose_b") - f1(r, "ensemble_pose"), 1))
                                            for r in report["rows"] if f1(r, "ensemble_pose_b") < f1(r, "ensemble_pose") - EQUAL]
    if not worse:
        report["decision"] = "a: v4b replaces v4 (v4 file kept as fallback)"
        report["far_face_model"] = "v4b"
    else:
        best = max(("v4b", "ensemble_pose_b", "far_mix"), key=lambda n: means[n])
        report["far_face_model"] = best if means[best] > means["ensemble_pose"] else "ensemble_pose"
        report["decision"] = (f"b: size-aware - far faces (20-35 px) use {report['far_face_model']}"
                              if report["far_face_model"] != "ensemble_pose" else "b: keep ensemble_pose for far faces")
    print("Decision:", report["decision"], "| v4b worse than v4 at", len(worse), "of", len(report["rows"]), "| 20-32 px means:", means)
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "size_pose_comparison.json"), "w") as f:
        json.dump(report, f, indent=2)
    write_markdown(report)


def write_markdown(report):
    lines = ["# v3 / v4 / v4b / ensembles by face size and head turn (final upgrade, Part 2)", "",
             "Made by `tools/models/v4b_compare.py`. Macro-F1 on the 7,178 FER2013 test faces (FER+ labels: 7,016 faces), "
             "turned (simulated) and made small (simulated). Mirror averaging on. "
             f"far_mix = {report['far_mix_v3_weight']} × v3 + {1 - report['far_mix_v3_weight']:.1f} × v4b "
             "(weight from validation faces made 20-35 px).", ""]
    lines += ["v3 + v4 (current) and v3 + v4b use the same weights: v3 counts "
              f"{report['ensemble_weights']['frontal_v3']} for straight faces (< {config.ENSEMBLE_FRONTAL_YAW}°) and "
              f"{report['ensemble_weights']['side_v3']} for turned faces. "
              f"(The validation-tuned far_mix chose {report['far_mix_v3_weight']} × v3, so it is shown only in the JSON.)", ""]
    for labels, title in (("ferplus", "FER+ labels"), ("original", "Original FER2013 labels")):
        lines += [f"## {title}", ""]
        for angle in ANGLES:
            lines += [f"**{'Straight' if angle == 0 else f'{angle}° head turn'}**", "",
                      "| Size | " + " | ".join(f"{t} F1 | {t} acc." for _, t in SHOWN) + " |",
                      "|---|" + "---|" * (2 * len(SHOWN))]
            for row in [r for r in report["rows"] if r["angle"] == angle]:
                lines.append(f"| {row['size']} px | " + " | ".join(
                    f"{row[n][labels]['macro_f1']}% | {row[n][labels]['accuracy']}%" for n, _ in SHOWN) + " |")
            lines.append("")
        lines += [f"<details><summary>v3 and v4 alone ({title})</summary>", "",
                  "| Angle | Size | v3 F1 | v3 acc. | v4 F1 | v4 acc. |", "|---|---|---|---|---|---|"]
        lines += [f"| {r['angle']}° | {r['size']} px | {r['v3'][labels]['macro_f1']}% | {r['v3'][labels]['accuracy']}% | "
                  f"{r['v4'][labels]['macro_f1']}% | {r['v4'][labels]['accuracy']}% |" for r in report["rows"]]
        lines += ["", "</details>", ""]
    lines += ["## Decision (FER+ labels, macro-F1)", "",
              f"- v4b more than {EQUAL} points worse than v4 at {len(report['v4b_worse_than_v4_at'])} of "
              f"{len(report['rows'])} size × angle combinations: "
              + (", ".join(f"{a}° {s} px ({d:+.1f})" for a, s, d in report["v4b_worse_than_v4_at"]) or "none"),
              f"- v3 + v4b more than {EQUAL} points worse than v3 + v4 at {len(report['v3_v4b_worse_than_v3_v4_at'])} of "
              f"{len(report['rows'])}: " + (", ".join(f"{a}° {s} px ({d:+.1f})" for a, s, d in report["v3_v4b_worse_than_v3_v4_at"]) or "none"),
              f"- Mean macro-F1 at 20-32 px: " + ", ".join(f"{k} {v}%" for k, v in report["mean_ferplus_f1_20_32px"].items()),
              f"- **{report['decision']}**", "",
              "Turned and small faces are simulated; the real room is checked with tools/camera/camera_test.py and the observer study."]
    with open(os.path.join(OUT, "size_pose_comparison.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
