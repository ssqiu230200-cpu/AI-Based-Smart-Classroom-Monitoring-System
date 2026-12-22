# ============================================================
# SMART CLASSROOM - Upgrade Step G, part 3: v3 vs v4 vs ensemble_pose (v3 + v4 together)
#
#   1. Weights chosen on the VALIDATION pictures (v3's own validation set - neither model trained on them):
#        frontal weight: on the straight faces          side weight: on the same faces turned 20-45 degrees
#   2. TEST (used only here, once): the 7,178 FER2013 test faces straight and turned 15 / 30 / 45 degrees
#      (tools/models/pose_warp.py, half to each side). Labels: original FER2013 (as all v3 results) and FER+ majority.
#   3. Side limit: the largest tested turn where ensemble_pose keeps macro-F1 within 5 points of v3 on straight
#      faces (the same "still works" rule as Step F). Beyond it: no emotion, only the head direction.
#   4. FPS with 25 faces: the real camera engine with MODEL_MODE "v3" and "ensemble_pose".
#   5. ensemble_pose becomes the default only if it is not worse on straight faces AND better on turned faces.
# Numbers only, memory only.
#
#   python tools\models\v4_compare.py          (about 10 minutes)
# Output: results\model_v4\comparison.json + comparison.md
# ============================================================

import json
import os
import sys

import numpy as np
from sklearn.metrics import f1_score
from tensorflow.keras.models import load_model

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from models.classifier import compiled, EmotionClassifier
from tools.models.pose_warp import yaw_warp
from tools.datasets.prepare_ferplus import DATA

ANGLES = [15, 30, 45]
WORKS_WITHIN = 5.0
WEIGHTS = [round(w, 1) for w in np.arange(0, 1.01, 0.1)]       # weight of v3 (v4 gets the rest)
OUT = os.path.join("results", "model_v4")


def turned(faces, angle, seed):
    """Every face turned by `angle` degrees, half to the left and half to the right (fixed seed)."""
    signs = np.random.default_rng(seed).choice([-1, 1], len(faces))
    return np.array([yaw_warp(f, s * angle) for f, s in zip(faces, signs)])


def turned_range(faces, low, high, seed):
    rng = np.random.default_rng(seed)
    return np.array([yaw_warp(f, rng.choice([-1, 1]) * rng.uniform(low, high)) for f in faces])


def probabilities(run, faces, mirror=None):
    batch = (faces.astype(np.float32) / 255.0)[..., None]
    return np.concatenate([EmotionClassifier.run(run, batch[i:i + 512], mirror) for i in range(0, len(batch), 512)])


def scores(prob, truth):
    predicted = prob.argmax(axis=1)
    return {"accuracy": round(100 * float(np.mean(predicted == truth)), 1),
            "macro_f1": round(100 * f1_score(truth, predicted, average="macro"), 1)}


def best_weight(p3, p4, truth):
    """The v3 weight with the best macro-F1 (ties: the one closer to 0.5)."""
    results = [(f1_score(truth, (w * p3 + (1 - w) * p4).argmax(axis=1), average="macro"), -abs(w - 0.5), w) for w in WEIGHTS]
    return max(results)[2]


def fps_with_25_faces():
    from tools.speed.benchmark_fps import classroom_picture, measure_engine
    picture, result = classroom_picture(25), {}
    for mode in ("v3", "ensemble_pose"):
        config.MODEL_MODE = mode
        measured = measure_engine(picture)
        result[mode] = {"fps": measured["fps"]["mean"], "latency_ms": round(measured["latency_ms"]["mean"])}
    config.MODEL_MODE = "v3"
    return result


def main():
    import argparse
    parser = argparse.ArgumentParser(description="v3 vs v4 vs ensemble_pose")
    parser.add_argument("--labels", choices=("original", "ferplus"), default="original",
                        help="which labels decide the weights, the side limit and the recommendation")
    parser.add_argument("--ensemble-mirror", choices=("on", "off"), default="on",
                        help="mirror averaging inside ensemble_pose (v3 alone always as live: with mirror averaging)")
    args = parser.parse_args()
    labels, mirror = args.labels, args.ensemble_mirror == "on"
    config.ENSEMBLE_MIRROR_AVERAGING = mirror
    data = np.load(DATA)
    run3 = compiled(load_model(os.path.join(config.MODELS_DIR, config.MODEL_FILES["v3"]), compile=False))
    run4 = compiled(load_model(config.V4_MODEL_PATH, compile=False))

    # 1. Weights on the validation pictures (original labels, or FER+ majority for faces with a usable FER+ vote)
    if labels == "ferplus":
        keep = data["val_usable"]
        val_x, val_y = data["val_x"][keep], data["val_soft"][keep].argmax(axis=1)
    else:
        val_x, val_y = data["val_x"], data["val_label"]
    # (the ensemble's own mirror setting is used for its weights)
    w_front = best_weight(probabilities(run3, val_x, mirror), probabilities(run4, val_x, mirror), val_y)
    side_x = turned_range(val_x, config.ENSEMBLE_FRONTAL_YAW, 45, seed=1)
    w_side = best_weight(probabilities(run3, side_x, mirror), probabilities(run4, side_x, mirror), val_y)
    print(f"Weights from validation: frontal {w_front} x v3 + {1 - w_front:.1f} x v4 · side {w_side} x v3 + {1 - w_side:.1f} x v4")

    # 2. Test: straight and turned faces, original FER2013 labels and FER+ majority labels
    test_x, test_y = data["test_x"], data["test_label"]
    plus = data["test_usable"]
    plus_y = data["test_soft"].argmax(axis=1)
    report = {"decided_by": labels, "ensemble_mirror": mirror, "weights": {"frontal_v3": w_front, "side_v3": w_side},
              "test_faces": int(len(test_x)), "ferplus_faces": int(plus.sum()), "rows": []}
    for angle in [0] + ANGLES:
        faces = test_x if angle == 0 else turned(test_x, angle, seed=2 + angle)
        p3, p4 = probabilities(run3, faces), probabilities(run4, faces)          # alone: as live (mirror averaging)
        e3, e4 = (p3, p4) if mirror else (probabilities(run3, faces, False), probabilities(run4, faces, False))
        w = w_front if angle < config.ENSEMBLE_FRONTAL_YAW else w_side
        pe = w * e3 + (1 - w) * e4
        row = {"angle": angle}
        for name, prob in (("v3", p3), ("v4", p4), ("ensemble_pose", pe)):
            row[name] = scores(prob, test_y) | {"ferplus": scores(prob[plus], plus_y[plus])}
        report["rows"].append(row)
        print(f"{angle:2} deg: " + " | ".join(f"{n} acc {row[n]['accuracy']}% F1 {row[n]['macro_f1']}%"
                                              for n in ("v3", "v4", "ensemble_pose")))

    # 3. Side limit (the "still works" rule of Step F), with the labels that decide
    def f1(row, name):
        return row[name]["ferplus"]["macro_f1"] if labels == "ferplus" else row[name]["macro_f1"]
    straight_v3 = f1(report["rows"][0], "v3")
    reliable = [r["angle"] for r in report["rows"][1:] if f1(r, "ensemble_pose") >= straight_v3 - WORKS_WITHIN]
    side_angles = [a for a in reliable if a >= config.ENSEMBLE_FRONTAL_YAW]
    report["side_limit"] = max(side_angles) if side_angles else config.ENSEMBLE_FRONTAL_YAW
    report["works_within_points"] = WORKS_WITHIN

    # 4. Speed, 5. decision
    report["fps_25_faces"] = fps_with_25_faces()
    straight = report["rows"][0]
    side_rows = [r for r in report["rows"] if r["angle"] >= config.ENSEMBLE_FRONTAL_YAW]
    better_side = np.mean([f1(r, "ensemble_pose") for r in side_rows]) > np.mean([f1(r, "v3") for r in side_rows])
    not_worse = f1(straight, "ensemble_pose") >= f1(straight, "v3") - 0.2
    report["recommended_mode"] = "ensemble_pose" if better_side and not_worse else "v3"
    print(f"Side limit: {report['side_limit']} deg · FPS 25 faces: {report['fps_25_faces']} · "
          f"recommended MODEL_MODE = {report['recommended_mode']}")
    os.makedirs(OUT, exist_ok=True)
    suffix = ("" if labels == "original" else "_ferplus") + ("" if mirror else "_nomirror")
    with open(os.path.join(OUT, f"comparison{suffix}.json"), "w") as f:
        json.dump(report, f, indent=2)
    write_markdown(report, suffix)
    print(f"Saved {OUT}")


def write_markdown(report, suffix=""):
    def cell(row, name, key="macro_f1", plus=False):
        values = row[name]["ferplus"] if plus else row[name]
        return f"{values['accuracy']}% / {values[key]}%"
    names = {"v3": "v3 (my CNN)", "v4": "v4 (my CNN, FER+ + head turns)", "ensemble_pose": "ensemble_pose (v3 + v4)"}
    header = "| Model | Straight | 15° | 30° | 45° |\n|---|---|---|---|---|\n"
    table = lambda plus: header + "\n".join(  # noqa: E731
        f"| {names[n]} | " + " | ".join(cell(r, n, plus=plus) for r in report["rows"]) + " |" for n in names)
    fps = report["fps_25_faces"]
    w = report["weights"]
    text = f"""# v3 vs v4 vs ensemble_pose (upgrade Step G)

Made by `tools/models/v4_compare.py`. Accuracy / macro-F1 on the 7,178 FER2013 test faces, straight and turned (simulated
head turn, `tools/models/pose_warp.py`). Weights, side limit and recommendation decided with the
**{'FER+' if report['decided_by'] == 'ferplus' else 'original FER2013'} labels**; mirror averaging inside the
ensemble: **{'on' if report['ensemble_mirror'] else 'off'}** (v3 and v4 alone: on, as in the live system).
Weights chosen on v3's validation pictures (not on the test):
frontal {w['frontal_v3']} × v3 + {1 - w['frontal_v3']:.1f} × v4 · side {w['side_v3']} × v3 + {1 - w['side_v3']:.1f} × v4.

**Original FER2013 labels** (as all earlier v3 results):

{table(False)}

**FER+ majority labels** ({report['ferplus_faces']} test faces with a usable FER+ vote):

{table(True)}

**Speed with 25 faces** (real camera engine): v3 {fps['v3']['fps']} FPS / {fps['v3']['latency_ms']} ms ·
ensemble_pose {fps['ensemble_pose']['fps']} FPS / {fps['ensemble_pose']['latency_ms']} ms.

**Side limit:** {report['side_limit']}° (largest tested turn where ensemble_pose keeps macro-F1 within
{report['works_within_points']:g} points of v3 on straight faces). **Recommended MODEL_MODE:** `{report['recommended_mode']}`.

Note: the turned faces are a simple simulation (a flat face turned like a card). v4 was trained with the same kind of
turn, so on these pictures it has an advantage; a real head turn also hides part of the face. Check in a real room.
"""
    with open(os.path.join(OUT, f"comparison{suffix}.md"), "w", encoding="utf-8") as f:
        f.write(text)


if __name__ == "__main__":
    main()
