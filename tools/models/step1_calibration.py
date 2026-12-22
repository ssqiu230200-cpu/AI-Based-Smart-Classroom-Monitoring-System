# ============================================================
# SMART CLASSROOM - Model upgrade Step 1: fixes WITHOUT new training
#
# Two cheap fixes for the live mix (v3 + v4b), both learned ONLY on VALIDATION faces:
#   W  new mix weights: how much v3 counts for straight faces and for turned faces
#      (v3 alone is much better than v3 + v4b on KDEF: fear F1 52.4 vs 0.0)
#   B  per-emotion bias (logit adjustment): probability x e^bias, then made to add up to 1 again, so rare
#      emotions (fear, disgust) are not always pushed down to neutral / sad
# Validation faces (never the test sets):
#   FER+ validation (v3's own validation pictures, FER+ labels) - straight and turned 45 deg (simulated)
#   KDEF validation people (6 people, tools/datasets/prepare_kdef.py) - straight + 45 deg, head turn measured by YuNet
# Goal while tuning = mean of (FER+ validation macro-F1, KDEF validation macro-F1).
# "safe" versions: a change is only accepted if FER+ validation accuracy on straight faces does not go down
#   (guards the 80% rule - but still only with validation faces).
#
# Test sets (only used AFTER tuning, for the report):
#   FER+ test straight 48 px (the 80% rule: v3 + v4b = 80.0%), RAF-DB test, KDEF test (straight / 45 deg),
#   the 45 deg test (FER+ and RAF-DB turned 45 deg, simulated) and the 20 px test (FER+ and RAF-DB at 20 px).
#
#   python tools\models\step1_calibration.py          (about 10-15 minutes, below-normal priority)
# Output: results\model_v4c\step1_calibration.json + step1_calibration.md (numbers only)
# ============================================================

import json
import os
import sys
import time

import cv2
import numpy as np
from sklearn.metrics import confusion_matrix, f1_score
from tensorflow.keras.models import load_model

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from models.classifier import compiled, temper
from tools.datasets.prepare_ferplus import DATA
from tools.datasets.prepare_kdef import KDEF_DATA, OUT
from tools.datasets.raf_db_test import LABELS, RAF_DIR, live_face, probabilities, read_labels
from tools.evaluation.step_h_eval import ece
from tools.models.v4b_compare import seen_at, turned

WATCH = ["angry", "disgust", "fear", "sad"]
WEIGHT_GRID = np.round(np.arange(0.0, 1.001, 0.1), 1)
BIAS_GRID = np.round(np.arange(-1.5, 1.501, 0.1), 1)
FIXED_CLASS = LABELS.index("happy")           # adding the same number to every bias changes nothing -> happy stays 0


def macro_f1(prob, truth):
    return 100 * f1_score(truth, prob.argmax(axis=1), average="macro", labels=range(7))


def accuracy(prob, truth):
    return 100 * float(np.mean(prob.argmax(axis=1) == truth))


def report(prob, truth):
    predicted = prob.argmax(axis=1)
    per = f1_score(truth, predicted, average=None, labels=range(7))
    return {"accuracy": round(accuracy(prob, truth), 1), "macro_f1": round(100 * float(per.mean()), 1),
            "per_emotion_f1": {LABELS[i]: round(100 * float(v), 1) for i, v in enumerate(per)},
            "ece": ece(prob, truth), "confusion": confusion_matrix(truth, predicted, labels=range(7)).tolist()}


class Part:
    """One group of faces: each model's tempered probabilities + whether each face counts as 'straight'."""

    def __init__(self, runs, faces, truth, straight):
        self.truth, self.straight = truth, np.asarray(straight, bool)
        self.p3 = temper(probabilities(runs["v3"], faces), config.TEMPERATURES["v3"])
        self.p4 = temper(probabilities(runs["v4b"], faces), config.TEMPERATURES["v4b"])

    def mix(self, w_front, w_side, bias=None):
        w = np.where(self.straight, w_front, w_side)[:, None]
        p = w * self.p3 + (1 - w) * self.p4
        if bias is not None:
            p = p * np.exp(np.asarray(bias))[None, :]
            p = p / p.sum(axis=1, keepdims=True)
        return p


def straight_by_yaw(yaws):
    """The live rule: no head turn measured, or less than ENSEMBLE_FRONTAL_YAW -> straight-face weight."""
    return [np.isnan(y) or abs(y) < config.ENSEMBLE_FRONTAL_YAW for y in yaws]


def goal(val, w_front, w_side, bias=None):
    """Tuning goal on VALIDATION: mean of FER+ macro-F1 (straight and 45 deg) and KDEF macro-F1."""
    fer = (macro_f1(val["fer_0"].mix(w_front, w_side, bias), val["fer_0"].truth)
           + macro_f1(val["fer_45"].mix(w_front, w_side, bias), val["fer_45"].truth)) / 2
    kdef = macro_f1(val["kdef"].mix(w_front, w_side, bias), val["kdef"].truth)
    return (fer + kdef) / 2


def guard(val, w_front, w_side, bias, floor):
    return accuracy(val["fer_0"].mix(w_front, w_side, bias), val["fer_0"].truth) >= floor - 1e-9


def tune_weights(val, floor=None):
    best = None
    for wf in WEIGHT_GRID:
        for ws in WEIGHT_GRID:
            if floor is not None and not guard(val, wf, ws, None, floor):
                continue
            g = goal(val, wf, ws)
            if best is None or g > best[0] + 1e-9:
                best = (g, float(wf), float(ws))
    return best[1], best[2]


def tune_bias(val, w_front, w_side, floor=None, passes=3):
    """Coordinate search: one emotion's bias at a time over BIAS_GRID, keeping the best goal."""
    bias = np.zeros(7)
    best = goal(val, w_front, w_side, bias)
    for _ in range(passes):
        changed = False
        for c in range(7):
            if c == FIXED_CLASS:
                continue
            for value in BIAS_GRID:
                trial = bias.copy()
                trial[c] = value
                if floor is not None and not guard(val, w_front, w_side, trial, floor):
                    continue
                g = goal(val, w_front, w_side, trial)
                if g > best + 1e-6:
                    best, bias, changed = g, trial, True
        if not changed:
            break
    return [round(float(b), 2) for b in bias]


def main():
    started = time.time()
    fer = np.load(DATA)
    fer = {k: fer[k] for k in fer.files}
    kdef = np.load(KDEF_DATA)
    kdef = {k: kdef[k] for k in kdef.files}
    runs = {name: compiled(load_model(os.path.join(config.MODELS_DIR, config.MODEL_FILES[name]), compile=False))
            for name in ("v3", "v4b")}

    # ---- validation faces ----
    usable = fer["val_usable"]
    fer_val_x, fer_val_y = fer["val_x"][usable], fer["val_soft"][usable].argmax(axis=1)
    kv = kdef["part"] == "val"
    val = {"fer_0": Part(runs, fer_val_x, fer_val_y, np.ones(len(fer_val_y))),
           "fer_45": Part(runs, turned(fer_val_x, 45, seed=101), fer_val_y, np.zeros(len(fer_val_y))),
           "kdef": Part(runs, kdef["x"][kv], kdef["label"][kv], straight_by_yaw(kdef["yaw"][kv]))}
    print(f"validation: FER+ {len(fer_val_y)} (x2: straight + 45 deg), KDEF {int(kv.sum())} faces", flush=True)

    # ---- tuning (validation only) ----
    live = (config.ENSEMBLE_FRONTAL_WEIGHT_V3, config.ENSEMBLE_SIDE_WEIGHT_V3)
    floor = accuracy(val["fer_0"].mix(*live), val["fer_0"].truth)
    variants = {"live": {"weights": live, "bias": None}}
    w = tune_weights(val)
    w_safe = tune_weights(val, floor)
    variants["W"] = {"weights": w, "bias": None}
    variants["W safe"] = {"weights": w_safe, "bias": None}
    variants["B"] = {"weights": live, "bias": tune_bias(val, *live)}
    variants["B safe"] = {"weights": live, "bias": tune_bias(val, *live, floor=floor)}
    variants["W+B"] = {"weights": w, "bias": tune_bias(val, *w)}
    variants["W+B safe"] = {"weights": w_safe, "bias": tune_bias(val, *w_safe, floor=floor)}
    for name, v in variants.items():
        v["validation_goal"] = round(goal(val, *v["weights"], v["bias"]), 2)
        v["validation_fer_straight_accuracy"] = round(accuracy(val["fer_0"].mix(*v["weights"], v["bias"]), val["fer_0"].truth), 2)
        print(f"{name:9} weights {v['weights']} bias {v['bias']} | val goal {v['validation_goal']} | "
              f"FER+ val acc {v['validation_fer_straight_accuracy']}", flush=True)

    # ---- test faces (used only now) ----
    plus = fer["test_usable"]
    fer_x, fer_y = fer["test_x"][plus], fer["test_soft"].argmax(axis=1)[plus]
    rows = read_labels("test")
    detector = cv2.FaceDetectorYN_create(config.YUNET_PATH, "", (200, 200), score_threshold=config.YUNET_SCORE_THRESHOLD)
    raf_x = np.array([live_face(detector, cv2.imread(os.path.join(RAF_DIR, "aligned", n)))[0] for n, _ in rows])
    raf_y = np.array([label for _, label in rows])
    kt = kdef["part"] == "test"
    ks = kt & (kdef["angle"] == "S")
    kh = kt & (kdef["angle"] != "S")
    tests = {
        "FER+ straight 48 px": Part(runs, fer_x, fer_y, np.ones(len(fer_y))),
        "RAF-DB straight 48 px": Part(runs, raf_x, raf_y, np.ones(len(raf_y))),
        "KDEF straight": Part(runs, kdef["x"][ks], kdef["label"][ks], straight_by_yaw(kdef["yaw"][ks])),
        "KDEF 45 deg": Part(runs, kdef["x"][kh], kdef["label"][kh], straight_by_yaw(kdef["yaw"][kh])),
        "FER+ 45 deg": Part(runs, turned(fer_x, 45, seed=47), fer_y, np.zeros(len(fer_y))),
        "RAF-DB 45 deg": Part(runs, turned(raf_x, 45, seed=52), raf_y, np.zeros(len(raf_y))),
        "FER+ 20 px": Part(runs, seen_at(fer_x, 20), fer_y, np.ones(len(fer_y))),
        "RAF-DB 20 px": Part(runs, seen_at(raf_x, 20), raf_y, np.ones(len(raf_y))),
    }
    result = {"validation_faces": {"fer_plus": int(len(fer_val_y)), "kdef": int(kv.sum())},
              "fer_val_straight_accuracy_live": round(floor, 2), "variants": {}}
    for name, v in variants.items():
        result["variants"][name] = {"weights": {"straight_v3": v["weights"][0], "turned_v3": v["weights"][1]},
                                    "bias": dict(zip(LABELS, v["bias"])) if v["bias"] else None,
                                    "validation_goal": v["validation_goal"],
                                    "validation_fer_straight_accuracy": v["validation_fer_straight_accuracy"],
                                    "tests": {t: report(part.mix(*v["weights"], v["bias"]), part.truth)
                                              for t, part in tests.items()}}
        r = result["variants"][name]["tests"]
        print(f"{name:9} | FER+ {r['FER+ straight 48 px']['accuracy']} | KDEF S F1 {r['KDEF straight']['macro_f1']} "
              f"fear {r['KDEF straight']['per_emotion_f1']['fear']} | RAF F1 {r['RAF-DB straight 48 px']['macro_f1']}", flush=True)
    # ---- student's question: MORE v3 for straight faces? (turned weight as live; a report, not tuning) ----
    result["straight_sweep"] = []
    for wf in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 1.0):
        row = {"straight_v3": wf, "validation_goal": round(goal(val, wf, live[1]), 2),
               "validation_fer_straight_accuracy": round(accuracy(val["fer_0"].mix(wf, live[1]), val["fer_0"].truth), 2),
               "validation_kdef_macro_f1": round(macro_f1(val["kdef"].mix(wf, live[1]), val["kdef"].truth), 1)}
        for t in ("FER+ straight 48 px", "KDEF straight", "RAF-DB straight 48 px"):
            r = report(tests[t].mix(wf, live[1]), tests[t].truth)
            row[t] = {k: r[k] for k in ("accuracy", "macro_f1")}
            row[t]["fear_f1"], row[t]["disgust_f1"] = r["per_emotion_f1"]["fear"], r["per_emotion_f1"]["disgust"]
        result["straight_sweep"].append(row)
        print(f"straight v3 {wf}: val goal {row['validation_goal']} | FER+ test {row['FER+ straight 48 px']['accuracy']} "
              f"| KDEF S F1 {row['KDEF straight']['macro_f1']} fear {row['KDEF straight']['fear_f1']}", flush=True)
    result["minutes"] = round((time.time() - started) / 60, 1)
    with open(os.path.join(OUT, "step1_calibration.json"), "w") as f:
        json.dump(result, f, indent=2)
    write_markdown(result)


def write_markdown(result):
    v = result["variants"]
    names = list(v)
    lines = ["# Step 1 – fixes without new training (mix weights + per-emotion bias)", "",
             "Made by `tools/models/step1_calibration.py`. Everything was tuned on VALIDATION faces only "
             f"(FER+ validation {result['validation_faces']['fer_plus']} faces, straight + simulated 45°; KDEF "
             f"validation {result['validation_faces']['kdef']} faces, 6 people). Test sets were used only for this "
             "report. \"safe\" = a change was accepted only if FER+ validation accuracy (straight) did not go down.", "",
             "## Summary (simple)", "",
             "- **Fear cannot be fixed without training.** No bias option made the live mix say \"fear\" on KDEF "
             "straight faces (F1 stays 0.0). More v3 for straight faces brings fear back (KDEF fear F1 52.4 at v3 weight "
             "1.0), but FER+ accuracy falls below 80.0% from weight 0.4 on (79.3%) - see the sweep table.",
             "- **Disgust improves with the bias** (KDEF straight 69.8 -> 79-82), but every bias option fails the 80% "
             "rule on the FER+ test (77.7-79.6%).",
             "- **Only option W passes the 80% rule** (FER+ 80.0%, straight faces unchanged): more v3 for TURNED faces "
             "(0.7 instead of 0.1). Real 45° KDEF faces: 39.2% / 32.2% -> 51.5% / 46.1% (angry, sad, surprise, neutral, "
             "happy all better; disgust 25.0 -> 16.4). But simulated 45° faces get worse (FER+ 71.8% / 58.6% -> 59.2% / "
             "50.9%, RAF-DB 60.9% / 39.9% -> 52.6% / 36.8%). Real photos vs a simulation disagree -> student's choice.",
             "- **Speed:** the same (25 faces 258.4 ms off vs 259.1 ms on, `results/model_v4c/step1_speed.json`).",
             "- Both switches are in config.py and OFF (`ENSEMBLE_TUNED_WEIGHTS`, `CLASS_BIAS_CALIBRATION`).", "",
             "## What each option is", "", "| Option | v3 weight straight | v3 weight turned | Bias (angry, disgust, fear, happy, neutral, sad, surprise) |",
             "|---|---|---|---|"]
    for n in names:
        b = v[n]["bias"]
        lines.append(f"| {n} | {v[n]['weights']['straight_v3']} | {v[n]['weights']['turned_v3']} | "
                     + (", ".join(f"{b[e]:+.1f}" for e in LABELS) if b else "none") + " |")
    lines += ["", "## Main table (accuracy / macro-F1)", "",
              "| Test set | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for t in v["live"]["tests"]:
        lines.append(f"| {t} | " + " | ".join(f"{v[n]['tests'][t]['accuracy']}% / {v[n]['tests'][t]['macro_f1']}%"
                                             for n in names) + " |")
    lines += ["", "**80% rule** (FER+ test, straight 48 px, accuracy ≥ 80.0%): " + "; ".join(
        f"{n} {v[n]['tests']['FER+ straight 48 px']['accuracy']}% "
        f"{'OK' if v[n]['tests']['FER+ straight 48 px']['accuracy'] >= 80.0 else '**NO**'}" for n in names), ""]
    for t in ("KDEF straight", "KDEF 45 deg", "FER+ straight 48 px", "RAF-DB straight 48 px", "FER+ 45 deg",
              "RAF-DB 45 deg", "FER+ 20 px", "RAF-DB 20 px"):
        lines += [f"## F1 per emotion – {t}", "", "| Emotion | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
        for e in LABELS:
            mark = "**" if e in WATCH else ""
            lines.append(f"| {mark}{e}{mark} | " + " | ".join(f"{v[n]['tests'][t]['per_emotion_f1'][e]}" for n in names) + " |")
        lines.append("")
    lines += ["## More v3 for straight faces? (turned faces stay at the live 0.1)", "",
              "Validation columns decide; test columns are only shown to make the trade-off visible.", "",
              "| v3 weight straight | Val goal | Val FER+ acc | Val KDEF F1 | FER+ test acc (≥ 80.0?) | FER+ test F1 | "
              "KDEF straight acc / F1 | KDEF fear F1 | KDEF disgust F1 | RAF-DB acc / F1 | RAF-DB fear F1 |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in result["straight_sweep"]:
        f, k, a = r["FER+ straight 48 px"], r["KDEF straight"], r["RAF-DB straight 48 px"]
        lines.append(f"| {r['straight_v3']} | {r['validation_goal']} | {r['validation_fer_straight_accuracy']}% | "
                     f"{r['validation_kdef_macro_f1']}% | {f['accuracy']}% {'OK' if f['accuracy'] >= 80.0 else '**NO**'} | "
                     f"{f['macro_f1']}% | {k['accuracy']}% / {k['macro_f1']}% | {k['fear_f1']} | {k['disgust_f1']} | "
                     f"{a['accuracy']}% / {a['macro_f1']}% | {a['fear_f1']} |")
    lines.append("")
    lines += ["## ECE (confidence honesty, lower = better) – FER+ straight 48 px", "",
              "| " + " | ".join(names) + " |", "|" + "---|" * len(names),
              "| " + " | ".join(f"{v[n]['tests']['FER+ straight 48 px']['ece']}%" for n in names) + " |", ""]
    with open(os.path.join(OUT, "step1_calibration.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
