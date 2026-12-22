# ============================================================
# SMART CLASSROOM - angry vs sad check + v6b compared with the live model (numbers only)
#
#   --part angry     the LIVE model (v3 + v6-arch tuned, as in config.py): confusion matrix on FER+ test, RAF-DB
#                    test and KDEF test people (0 / 45 / 90 deg); how often angry is read as sad and sad as angry
#   --part accuracy  live model vs v6b alone vs v3 + v6b vs v3 + v6b TUNED (weights + per-emotion bias tuned on
#                    VALIDATION only, exactly like tools/models/final_candidates.py, same FER+ validation floor)
#   --part speed     CNN ms per face (25 faces), all candidates in turns
# Test faces are never used for tuning. KDEF test = the 14 test people (never trained on).
# Output: results\model_v6b\angry_sad.json/.md (+ confusion PNGs: numbers only), comparison.json/.md
# ============================================================

import argparse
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
from tools.models.final_candidates import candidate, fer_val_accuracy, goal, mix, tune
from tools.datasets.prepare_ferplus import DATA
from tools.datasets.prepare_kdef import KDEF_DATA
from tools.datasets.prepare_kdef_profile import PROFILE_DATA
from tools.datasets.prepare_raf_db import RAF_DATA
from tools.datasets.raf_db_test import LABELS, RAF_DIR, live_face, probabilities, read_labels
from tools.models.step1_calibration import report, straight_by_yaw
from tools.models.v4b_compare import turned
from tools.models.v5_compare import fit_temperature

OUT = os.path.join(config.BASE_DIR, "results", "model_v6b")
FILES = {"v3": config.MODEL_FILES["v3"], "v4b": config.MODEL_FILES["v4b"], "v6arch": config.MODEL_FILES["v6arch"],
         "v6b": "emotion_model_v6b_best.keras"}
ANGRY, SAD = LABELS.index("angry"), LABELS.index("sad")
WATCH = ["angry", "sad", "fear", "disgust"]


def live_candidate():
    """The live model exactly as config.py runs it now: v3 + v6-arch tuned weights and bias."""
    bias = [config.CLASS_BIAS[e] for e in LABELS] if config.CLASS_BIAS_CALIBRATION else None
    weights = ((config.TUNED_FRONTAL_WEIGHT_V3, config.TUNED_SIDE_WEIGHT_V3) if config.ENSEMBLE_TUNED_WEIGHTS
               else (config.ENSEMBLE_FRONTAL_WEIGHT_V3, config.ENSEMBLE_SIDE_WEIGHT_V3))
    return candidate(f"live ({config.LIVE_MODEL_SET})", ("v3", config.V4_MODEL), weights, bias)


def load_runs(names):
    return {m: compiled(load_model(os.path.join(config.MODELS_DIR, FILES[m]), compile=False)) for m in names
            if os.path.exists(os.path.join(config.MODELS_DIR, FILES[m]))}


def test_sets():
    """(faces, truth, straight?) per test set - prepared like the live system."""
    fer, kdef, prof = (dict(np.load(p)) for p in (DATA, KDEF_DATA, PROFILE_DATA))
    plus = fer["test_usable"]
    fer_x, fer_y = fer["test_x"][plus], fer["test_soft"].argmax(axis=1)[plus]
    rows = read_labels("test")
    detector = cv2.FaceDetectorYN_create(config.YUNET_PATH, "", (200, 200), score_threshold=config.YUNET_SCORE_THRESHOLD)
    raf_x = np.array([live_face(detector, cv2.imread(os.path.join(RAF_DIR, "aligned", n)))[0] for n, _ in rows])
    raf_y = np.array([label for _, label in rows])
    kt, pt = kdef["part"] == "test", prof["part"] == "test"
    ks, kh = kt & (kdef["angle"] == "S"), kt & (kdef["angle"] != "S")
    k = lambda m, d: (d["x"][m], d["label"][m], np.array(straight_by_yaw(d["yaw"][m])))   # noqa: E731
    return {"FER+ test": (fer_x, fer_y, np.ones(len(fer_y), bool)),
            "RAF-DB test": (raf_x, raf_y, np.ones(len(raf_y), bool)),
            "KDEF 0 deg": k(ks, kdef), "KDEF 45 deg": k(kh, kdef), "KDEF 90 deg": k(pt, prof)}


def angry_sad(confusion):
    m = np.asarray(confusion, float)
    rows = m.sum(axis=1)
    return {"angry_as_sad_pct": round(100 * m[ANGRY, SAD] / rows[ANGRY], 1) if rows[ANGRY] else None,
            "sad_as_angry_pct": round(100 * m[SAD, ANGRY] / rows[SAD], 1) if rows[SAD] else None,
            "angry_as_neutral_pct": round(100 * m[ANGRY, LABELS.index("neutral")] / rows[ANGRY], 1) if rows[ANGRY] else None,
            "angry_correct_pct": round(100 * m[ANGRY, ANGRY] / rows[ANGRY], 1) if rows[ANGRY] else None}


def save_png(matrix, title, path):
    """Confusion matrix as a picture of NUMBERS only (row %): no face is in it."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    m = np.asarray(matrix, float)
    pct = 100 * m / np.maximum(m.sum(axis=1, keepdims=True), 1)
    fig, ax = plt.subplots(figsize=(6, 5))
    ax.imshow(pct, cmap="Blues", vmin=0, vmax=100)
    ax.set_xticks(range(7), LABELS, rotation=45, ha="right")
    ax.set_yticks(range(7), LABELS)
    ax.set_xlabel("predicted")
    ax.set_ylabel("true")
    ax.set_title(title, fontsize=10)
    for i in range(7):
        for j in range(7):
            ax.text(j, i, f"{pct[i, j]:.0f}", ha="center", va="center", fontsize=8,
                    color="white" if pct[i, j] > 55 else "black")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def angry_part():
    live = live_candidate()
    runs = load_runs(live["models"])
    temps = {m: config.TEMPERATURES[m] for m in runs}
    result = {"model": live, "temperatures": temps, "tests": {}}
    for name, (x, y, st) in test_sets().items():
        p = {m: temper(probabilities(runs[m], x), temps[m]) for m in runs}
        r = report(mix(p, live, st), y)
        r.pop("ece", None)
        r.update(angry_sad(r["confusion"]))
        r["faces"] = int(len(y))
        result["tests"][name] = r
        save_png(r["confusion"], f"Live model - {name} (row %)",
                 os.path.join(OUT, f"confusion_live_{name.replace(' ', '_').replace('+', 'plus')}.png"))
        print(f"{name}: acc {r['accuracy']} F1 {r['macro_f1']} angry->sad {r['angry_as_sad_pct']}% "
              f"sad->angry {r['sad_as_angry_pct']}%", flush=True)
    with open(os.path.join(OUT, "angry_sad.json"), "w") as f:
        json.dump(result, f, indent=2)
    lines = ["# Angry vs sad - the live model (v3 + v6-arch tuned)", "",
             "Made by `tools/models/v6b_compare.py --part angry`. Numbers only. Rows = true emotion, % of that row.", "",
             "| Test set | Faces | Accuracy | Macro-F1 | Angry F1 | Angry correct | **Angry -> sad** | Angry -> neutral | **Sad -> angry** |",
             "|---|---|---|---|---|---|---|---|---|"]
    for name, r in result["tests"].items():
        lines.append(f"| {name} | {r['faces']} | {r['accuracy']}% | {r['macro_f1']}% | {r['per_emotion_f1']['angry']} | "
                     f"{r['angry_correct_pct']}% | **{r['angry_as_sad_pct']}%** | {r['angry_as_neutral_pct']}% | "
                     f"**{r['sad_as_angry_pct']}%** |")
    for name, r in result["tests"].items():
        lines += ["", f"## Confusion matrix - {name} (counts)", "", "| true \\ predicted | " + " | ".join(LABELS) + " |",
                  "|---|" + "---|" * 7]
        lines += [f"| {LABELS[i]} | " + " | ".join(str(v) for v in row) + " |" for i, row in enumerate(r["confusion"])]
    with open(os.path.join(OUT, "angry_sad.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def accuracy_part():
    """Like tools/models/final_candidates.py: temperatures + tuning on VALIDATION only, then the test sets."""
    started = time.time()
    fer, raf_val, kdef = (dict(np.load(p)) for p in (DATA, RAF_DATA, KDEF_DATA))
    runs = load_runs(("v3", "v4b", "v6arch", "v6b"))
    if "v6b" not in runs:
        raise SystemExit("emotion_model_v6b_best.keras not found - train it first (train_model_v6b.py)")
    usable = fer["val_usable"]
    fer_vx, fer_vy = fer["val_x"][usable], fer["val_soft"][usable].argmax(axis=1)
    kv = kdef["part"] == "val"
    raw_val = {"fer_0": (fer_vx, fer_vy, np.ones(len(fer_vy), bool)),
               "fer_45": (turned(fer_vx, 45, seed=101), fer_vy, np.zeros(len(fer_vy), bool)),
               "kdef": (kdef["x"][kv], kdef["label"][kv], np.array(straight_by_yaw(kdef["yaw"][kv]))),
               "raf": (raf_val["val_x"], raf_val["val_label"], np.ones(len(raf_val["val_label"]), bool))}
    raw_p = {s: {m: probabilities(runs[m], x) for m in runs} for s, (x, _, _) in raw_val.items()}
    temps = {m: config.TEMPERATURES[m] for m in ("v3", "v4b", "v6arch")}
    temps["v6b"] = fit_temperature(np.concatenate([raw_p[s]["v6b"] for s in ("fer_0", "raf", "kdef")]),
                                   np.concatenate([raw_val[s][1] for s in ("fer_0", "raf", "kdef")]))
    val = {s: {"p": {m: temper(raw_p[s][m], temps[m]) for m in runs}, "truth": y, "straight": st}
           for s, (_, y, st) in raw_val.items()}
    floor = fer_val_accuracy(val, candidate("v3 + v4b", ("v3", "v4b")))       # the same floor as before
    live = live_candidate()
    tuned = tune(val, ("v3", "v6b"), floor)
    tuned["name"] = "v3 + v6b tuned" + ("" if tuned["reached_floor"] else " (FER+ floor not reached)")
    cands = [live, candidate("v6b alone", ("v6b",)), candidate("v3 + v6b", ("v3", "v6b")), tuned]
    for c in cands:
        c["validation_goal"] = round(goal(val, c), 2)
        c["validation_fer_straight_accuracy"] = round(fer_val_accuracy(val, c), 2)
        c["tests"] = {}
    print(f"temperatures {temps} | floor {floor:.2f} | tuned {tuned['weights']} bias {tuned['bias']}", flush=True)
    for name, (x, y, st) in test_sets().items():
        p = {m: temper(probabilities(runs[m], x), temps[m]) for m in runs}
        for c in cands:
            r = report(mix(p, c, st), y)
            r.pop("ece", None)
            r.update(angry_sad(r["confusion"]))
            c["tests"][name] = r
        print(name, " | ".join(f"{c['name']} {c['tests'][name]['accuracy']}/{c['tests'][name]['macro_f1']}"
                               for c in cands), flush=True)
    result = {"temperatures": temps, "fer_val_floor": round(floor, 2), "candidates": cands,
              "minutes": round((time.time() - started) / 60, 1)}
    with open(os.path.join(OUT, "comparison.json"), "w") as f:
        json.dump(result, f, indent=2)
    write_markdown(result)


def speed_part():
    """CNN ms per face for 25 faces: each candidate's models, in turns (warming affects all the same)."""
    with open(os.path.join(OUT, "comparison.json")) as f:
        result = json.load(f)
    runs = load_runs(("v3", "v6arch", "v6b"))
    batch = np.random.default_rng(0).random((25, 48, 48, 1)).astype(np.float32)
    groups = [[runs[m] for m in c["models"]] for c in result["candidates"]]
    for g in groups:
        for _ in range(3):
            for r in g:
                EmotionClassifier.run(r, batch, True)
    times = [[] for _ in groups]
    for _ in range(6):
        for i, g in enumerate(groups):
            for _ in range(5):
                start = time.perf_counter()
                for r in g:
                    EmotionClassifier.run(r, batch, True)
                times[i].append((time.perf_counter() - start) * 1000)
    for c, t in zip(result["candidates"], times):
        c["ms_per_face"] = round(float(np.median(t)) / 25, 2)
        print(c["name"], c["ms_per_face"], "ms per face", flush=True)
    with open(os.path.join(OUT, "comparison.json"), "w") as f:
        json.dump(result, f, indent=2)
    write_markdown(result)


def fps_part():
    """Live engine with 25 faces (tools/speed/benchmark_fps.py picture): previous live mix (v3 + v6-arch tuned) vs
    v3 + v6b tuned, forward then backward order, the mean of both passes (same method as final_candidates.py)."""
    from unittest import mock
    from tools.speed.benchmark_fps import classroom_picture, measure_engine
    from tools.models.final_candidates import classifier_for
    with open(os.path.join(OUT, "comparison.json")) as f:
        result = json.load(f)
    new = (next((c for c in result["candidates"] if c["name"].startswith("v3 + v6b retuned")), None)
           or next(c for c in result["candidates"] if c["name"].startswith("v3 + v6b tuned")))
    pick = [next(c for c in result["candidates"] if c["name"].startswith("live")), new]
    files = dict(config.MODEL_FILES)
    picture = classroom_picture(25)
    with mock.patch.dict("tools.final_candidates.FILES", {"v6b": FILES["v6b"]}):
        classifiers = [classifier_for(c, result["temperatures"]) for c in pick]
    fps, latency = [[] for _ in pick], [[] for _ in pick]
    for order in (range(len(pick)), reversed(range(len(pick)))):
        for i in order:
            c, k = pick[i], classifiers[i]
            bias = dict(zip(LABELS, c["bias"])) if c["bias"] else config.CLASS_BIAS
            with mock.patch("models.classifier.EmotionClassifier", lambda k=k: k), \
                    mock.patch.object(config, "MODEL_FILES", files), \
                    mock.patch.object(config, "TUNED_FRONTAL_WEIGHT_V3", c["weights"][0]), \
                    mock.patch.object(config, "TUNED_SIDE_WEIGHT_V3", c["weights"][1]), \
                    mock.patch.object(config, "CLASS_BIAS", bias):
                run = measure_engine(picture)
            fps[i].append(run["fps"]["mean"])
            latency[i].append(run["latency_ms"]["mean"])
    for c, f, l in zip(pick, fps, latency):
        c["live_engine_25_faces"] = {"fps": {"mean": round(float(np.mean(f)), 1), "passes": f},
                                     "latency_ms": {"mean": round(float(np.mean(l)), 1), "passes": l}}
        print(f"{c['name']}: live engine 25 faces {c['live_engine_25_faces']['fps']['mean']} FPS "
              f"(passes {f}), latency {c['live_engine_25_faces']['latency_ms']['mean']} ms", flush=True)
    with open(os.path.join(OUT, "comparison.json"), "w") as f:
        json.dump(result, f, indent=2)
    write_markdown(result)


def write_markdown(result):
    cands = result["candidates"]
    names = [c["name"] for c in cands]
    lines = ["# v6b vs the live model (made by `tools/models/v6b_compare.py`, numbers only)", "",
             f"Temperatures (validation): {result['temperatures']}. Tuned: weights + bias on VALIDATION only, FER+ "
             f"validation accuracy kept >= {result['fer_val_floor']}% (same rule as `tools/models/final_candidates.py`).", "",
             "| Candidate | v3 weight straight / turned | Bias (angry ... surprise) |", "|---|---|---|"]
    for c in cands:
        w = f"{c['weights'][0]} / {c['weights'][1]}" if len(c["models"]) == 2 else "- (one model)"
        lines.append(f"| {c['name']} | {w} | " + (", ".join(f"{b:+.1f}" for b in c["bias"]) if c["bias"] else "none") + " |")
    lines += ["", "## Accuracy / macro-F1", "", "| Test set | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for t in cands[0]["tests"]:
        lines.append(f"| {t} | " + " | ".join(f"{c['tests'][t]['accuracy']}% / {c['tests'][t]['macro_f1']}%" for c in cands) + " |")
    lines.append("| **80% rule** (FER+ test >= 80.0%) | " + " | ".join(
        "OK" if c["tests"]["FER+ test"]["accuracy"] >= 80.0 else "**NO**" for c in cands) + " |")
    if "ms_per_face" in cands[0]:
        lines.append("| CNN ms per face (25 faces) | " + " | ".join(str(c["ms_per_face"]) for c in cands) + " |")
    if any("live_engine_25_faces" in c for c in cands):
        lines.append("| Live engine FPS, 25 faces | " + " | ".join(
            str(c["live_engine_25_faces"]["fps"]["mean"]) if "live_engine_25_faces" in c else "-" for c in cands) + " |")
    for t in cands[0]["tests"]:
        lines += ["", f"## {t}: weak emotions F1 and angry / sad mix-ups", "", "| | " + " | ".join(names) + " |",
                  "|---|" + "---|" * len(names)]
        for e in WATCH:
            lines.append(f"| {e} F1 | " + " | ".join(str(c["tests"][t]["per_emotion_f1"][e]) for c in cands) + " |")
        lines.append("| angry -> sad | " + " | ".join(f"{c['tests'][t]['angry_as_sad_pct']}%" for c in cands) + " |")
        lines.append("| sad -> angry | " + " | ".join(f"{c['tests'][t]['sad_as_angry_pct']}%" for c in cands) + " |")
    with open(os.path.join(OUT, "comparison.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--part", choices=["angry", "accuracy", "speed", "fps"], required=True)
    args = parser.parse_args()
    os.makedirs(OUT, exist_ok=True)
    {"angry": angry_part, "accuracy": accuracy_part, "speed": speed_part, "fps": fps_part}[args.part]()


if __name__ == "__main__":
    main()
