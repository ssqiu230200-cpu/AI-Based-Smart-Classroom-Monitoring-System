# ============================================================
# SMART CLASSROOM - Model upgrade, end of Step 3: FINAL CANDIDATES side by side (numbers only)
#
# Candidates: v3 + v4b (live now), v3 + v4c, v4c alone, v6-arch alone, v3 + v6-arch, and the best TUNED version.
# Tuned = "can FER+ >= 80.0% be recovered cheaply?": for v3 + v4c and v3 + v6-arch the two mix weights
#   (straight / turned faces, 0.0-1.0) and then a per-emotion bias are tuned on the VALIDATION faces only
#   (FER+ val straight + simulated 45 deg, KDEF val; goal = mean macro-F1, as Step 1), with a guard: FER+ validation
#   accuracy on straight faces must stay >= the live mix's own validation accuracy (the 80% rule, on validation).
#   The best of the two (validation goal) is "best tuned". Test sets are used only for the report.
# New models' temperatures are fitted on validation (FER+ val + RAF-DB val + KDEF val).
# Speed: (1) CNN time for 25 faces, (2) LIVE FPS: the real CameraEngine (as in the dashboard) on a 1280 x 720
#   in-memory picture with 25 FER2013 test faces (tools/speed/benchmark_fps.py), 12 s per candidate, one after another.
#
#   python tools\models\final_candidates.py --part accuracy     (about 20 minutes)
#   python tools\models\final_candidates.py --part fps          (about 3 minutes; close other programs first)
# Output: results\model_v4c\final_candidates.json (+ final_candidates.md)
# ============================================================

import argparse
import json
import os
import sys
import time
from unittest import mock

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
from tools.models.step1_calibration import BIAS_GRID, FIXED_CLASS, WEIGHT_GRID, accuracy, macro_f1, report, straight_by_yaw
from tools.models.v4b_compare import seen_at, turned
from tools.models.v5_compare import fit_temperature

FILES = {"v3": config.MODEL_FILES["v3"], "v4b": config.MODEL_FILES["v4b"], "v4c": "emotion_model_v4c_best.keras",
         "v6arch": "emotion_model_v6arch_best.keras"}
LIVE_W = (config.ENSEMBLE_FRONTAL_WEIGHT_V3, config.ENSEMBLE_SIDE_WEIGHT_V3)
RESULT = os.path.join(OUT, "final_candidates.json")
WATCH = ["fear", "disgust", "angry", "sad"]


def candidate(name, models, weights=None, bias=None):
    return {"name": name, "models": list(models), "weights": list(weights or LIVE_W), "bias": bias}


def mix(p, c, straight):
    if len(c["models"]) == 2:
        a, b = c["models"]
        w = np.where(straight, c["weights"][0], c["weights"][1])[:, None]
        out = w * p[a] + (1 - w) * p[b]
    else:
        out = p[c["models"][0]]
    if c["bias"] is not None:
        out = out * np.exp(np.asarray(c["bias"]))[None, :]
        out = out / out.sum(axis=1, keepdims=True)
    return out


def goal(val, c):
    fer = (macro_f1(mix(val["fer_0"]["p"], c, val["fer_0"]["straight"]), val["fer_0"]["truth"])
           + macro_f1(mix(val["fer_45"]["p"], c, val["fer_45"]["straight"]), val["fer_45"]["truth"])) / 2
    return (fer + macro_f1(mix(val["kdef"]["p"], c, val["kdef"]["straight"]), val["kdef"]["truth"])) / 2


def fer_val_accuracy(val, c):
    s = val["fer_0"]
    return accuracy(mix(s["p"], c, s["straight"]), s["truth"])


def tune(val, pair, floor):
    """Weights first (grid), then the bias (coordinate search); every step must keep FER+ val accuracy >= floor."""
    best = None
    for wf in WEIGHT_GRID:
        for ws in WEIGHT_GRID:
            c = candidate("", pair, (float(wf), float(ws)))
            if fer_val_accuracy(val, c) >= floor - 1e-9:
                g = goal(val, c)
                if best is None or g > best[0] + 1e-9:
                    best = (g, c)
    bias = np.zeros(7)
    if best is None:
        # no weights keep FER+ validation accuracy: take the weights with the HIGHEST FER+ val accuracy and let the
        # bias try to lift it to the floor (coordinate search on FER+ val accuracy only)
        c = max((candidate("", pair, (float(wf), float(ws))) for wf in WEIGHT_GRID for ws in WEIGHT_GRID),
                key=lambda k: fer_val_accuracy(val, k))
        acc = fer_val_accuracy(val, c)
        for _ in range(3):
            changed = False
            for k in range(7):
                if k == FIXED_CLASS:
                    continue
                for value in BIAS_GRID:
                    trial = bias.copy()
                    trial[k] = value
                    a = fer_val_accuracy(val, dict(c, bias=list(trial)))
                    if a > acc + 1e-9:
                        acc, bias, changed = a, trial, True
            if not changed:
                break
        c["reached_floor"] = acc >= floor - 1e-9
        c["max_fer_val_accuracy"] = round(acc, 2)
        if not c["reached_floor"]:
            c["bias"] = [round(float(b), 2) for b in bias] if bias.any() else None
            return c                                    # best possible, but the guard is NOT met (reported)
        best = (goal(val, dict(c, bias=list(bias))), c)
    else:
        best[1]["reached_floor"] = True
    g, c = best
    for _ in range(3):
        changed = False
        for k in range(7):
            if k == FIXED_CLASS:
                continue
            for value in BIAS_GRID:
                trial = bias.copy()
                trial[k] = value
                t = dict(c, bias=list(trial))
                if fer_val_accuracy(val, t) >= floor - 1e-9:
                    tg = goal(val, t)
                    if tg > g + 1e-6:
                        g, bias, changed = tg, trial, True
        if not changed:
            break
    c["bias"] = [round(float(b), 2) for b in bias] if bias.any() else None
    return c


def accuracy_part():
    started = time.time()
    fer, raf_val, kdef = (dict(np.load(p)) for p in (DATA, RAF_DATA, KDEF_DATA))
    have = {k: f for k, f in FILES.items() if os.path.exists(os.path.join(config.MODELS_DIR, f))}
    runs = {k: compiled(load_model(os.path.join(config.MODELS_DIR, f), compile=False)) for k, f in have.items()}

    usable = fer["val_usable"]
    fer_vx, fer_vy = fer["val_x"][usable], fer["val_soft"][usable].argmax(axis=1)
    kv = kdef["part"] == "val"
    raw_val = {"fer_0": (fer_vx, fer_vy, np.ones(len(fer_vy), bool)),
               "fer_45": (turned(fer_vx, 45, seed=101), fer_vy, np.zeros(len(fer_vy), bool)),
               "kdef": (kdef["x"][kv], kdef["label"][kv], np.array(straight_by_yaw(kdef["yaw"][kv]))),
               "raf": (raf_val["val_x"], raf_val["val_label"], np.ones(len(raf_val["val_label"]), bool))}
    raw_p = {s: {m: probabilities(runs[m], x) for m in runs} for s, (x, _, _) in raw_val.items()}
    temps = {"v3": config.TEMPERATURES["v3"], "v4b": config.TEMPERATURES["v4b"]}
    for m in runs:
        if m not in temps:
            temps[m] = fit_temperature(np.concatenate([raw_p[s][m] for s in ("fer_0", "raf", "kdef")]),
                                       np.concatenate([raw_val[s][1] for s in ("fer_0", "raf", "kdef")]))
    val = {s: {"p": {m: temper(raw_p[s][m], temps[m]) for m in runs}, "truth": y, "straight": st}
           for s, (_, y, st) in raw_val.items()}

    live = candidate("v3 + v4b (live)", ("v3", "v4b"))
    floor = fer_val_accuracy(val, live)
    cands = [live]
    for m in ("v4c", "v6arch"):
        if m in runs:
            cands += [candidate(f"v3 + {m}", ("v3", m)), candidate(f"{m} alone", (m,))]
    tuned = []
    for m in ("v4c", "v6arch"):
        if m in runs:
            t = tune(val, ("v3", m), floor)
            t["name"] = f"v3 + {m} tuned" + ("" if t["reached_floor"] else " (FER+ floor not reached)")
            tuned.append(t)
    for c in cands + tuned:
        c["validation_goal"] = round(goal(val, c), 2)
        c["validation_fer_straight_accuracy"] = round(fer_val_accuracy(val, c), 2)
    passing = [c for c in tuned if c["reached_floor"]] or tuned
    best_tuned = max(passing, key=lambda c: c["validation_goal"]) if passing else None
    if best_tuned:
        best_tuned["name"] += " (best tuned)"
    cands += tuned
    print(f"temperatures {temps} | FER+ val floor {floor:.2f}", flush=True)
    for c in cands:
        print(f"{c['name']}: weights {c['weights']} bias {c['bias']} | val goal {c['validation_goal']} | "
              f"FER+ val acc {c['validation_fer_straight_accuracy']}", flush=True)

    plus = fer["test_usable"]
    fer_x, fer_y = fer["test_x"][plus], fer["test_soft"].argmax(axis=1)[plus]
    rows = read_labels("test")
    detector = cv2.FaceDetectorYN_create(config.YUNET_PATH, "", (200, 200), score_threshold=config.YUNET_SCORE_THRESHOLD)
    raf_x = np.array([live_face(detector, cv2.imread(os.path.join(RAF_DIR, "aligned", n)))[0] for n, _ in rows])
    raf_y = np.array([label for _, label in rows])
    kt = kdef["part"] == "test"
    ks, kh = kt & (kdef["angle"] == "S"), kt & (kdef["angle"] != "S")
    one, zero = np.ones(len(fer_y), bool), np.zeros(len(fer_y), bool)
    tests = {"FER+ straight 48 px": (fer_x, fer_y, one),
             "RAF-DB straight 48 px": (raf_x, raf_y, np.ones(len(raf_y), bool)),
             "KDEF straight": (kdef["x"][ks], kdef["label"][ks], np.array(straight_by_yaw(kdef["yaw"][ks]))),
             "KDEF 45 deg": (kdef["x"][kh], kdef["label"][kh], np.array(straight_by_yaw(kdef["yaw"][kh]))),
             "FER+ 45 deg": (turned(fer_x, 45, seed=47), fer_y, zero),
             "RAF-DB 45 deg": (turned(raf_x, 45, seed=52), raf_y, np.zeros(len(raf_y), bool)),
             "FER+ 20 px": (seen_at(fer_x, 20), fer_y, one),
             "RAF-DB 20 px": (seen_at(raf_x, 20), raf_y, np.ones(len(raf_y), bool))}
    for c in cands:
        c["tests"] = {}
    for t, (x, y, st) in tests.items():
        p = {m: temper(probabilities(runs[m], x), temps[m]) for m in runs}
        for c in cands:
            c["tests"][t] = report(mix(p, c, st), y)
        print(t, " | ".join(f"{c['name']} {c['tests'][t]['accuracy']}/{c['tests'][t]['macro_f1']}" for c in cands), flush=True)
    result = {"temperatures": temps, "fer_val_floor": round(floor, 2),
              "best_tuned": best_tuned["name"] if best_tuned else None, "candidates": cands,
              "accuracy_minutes": round((time.time() - started) / 60, 1)}
    with open(RESULT, "w") as f:
        json.dump(result, f, indent=2)
    write_markdown(result)


# ---------------- speed ----------------
def classifier_for(c, temps):
    """An EmotionClassifier that runs exactly this candidate (patched config, memory only)."""
    files = dict(config.MODEL_FILES, v4c=FILES["v4c"], v6arch=FILES["v6arch"])
    path = {m: os.path.join(config.BASE_DIR, files[m]) for m in c["models"]}
    patches = [mock.patch.object(config, "MODEL_FILES", files),
               mock.patch.object(config, "TEMPERATURES", dict(config.TEMPERATURES, **temps))]
    if len(c["models"]) == 2:
        patches += [mock.patch.object(config, "V4_MODEL_PATH", path[c["models"][1]])]
        mode, first = "ensemble_pose", path["v3"]
    else:
        mode, first = "v3", path[c["models"][0]]
    for p in patches:
        p.start()
    try:
        return EmotionClassifier(first, mode)
    finally:
        for p in patches:
            p.stop()


def fps_part():
    from tools.speed.benchmark_fps import classroom_picture, measure_engine
    with open(RESULT) as f:
        result = json.load(f)
    temps = result["temperatures"]
    picture = classroom_picture(25)
    batch = np.random.default_rng(0).random((25, 48, 48, 1)).astype(np.float32)
    cands = result["candidates"]
    classifiers = [classifier_for(c, temps) for c in cands]
    runs = [[k._run_model] + ([k._run_v4] if k._run_v4 is not None else []) for k in classifiers]
    for r in runs:
        for _ in range(3):
            for m in r:
                EmotionClassifier.run(m, batch, True)
    # CNN time: all candidates IN TURNS (so the laptop getting warm affects every candidate the same)
    times = [[] for _ in cands]
    for _ in range(6):
        for i, r in enumerate(runs):
            for _ in range(5):
                start = time.perf_counter()
                for m in r:
                    EmotionClassifier.run(m, batch, True)
                times[i].append((time.perf_counter() - start) * 1000)
    for c, t in zip(cands, times):
        c["cnn_ms_25_faces"] = round(float(np.median(t)), 1)
        c["ms_per_face"] = round(float(np.median(t)) / 25, 2)
    # live engine: forward order, then backward order; the mean of both passes
    fps = [[] for _ in cands]
    latency = [[] for _ in cands]
    for order in (range(len(cands)), reversed(range(len(cands)))):
        for i in order:
            c, k = cands[i], classifiers[i]
            with mock.patch("models.classifier.EmotionClassifier", lambda k=k: k), \
                    mock.patch.object(config, "ENSEMBLE_FRONTAL_WEIGHT_V3", c["weights"][0]), \
                    mock.patch.object(config, "ENSEMBLE_SIDE_WEIGHT_V3", c["weights"][1]):
                run = measure_engine(picture)
            fps[i].append(run["fps"]["mean"])
            latency[i].append(run["latency_ms"]["mean"])
    for c, f, l in zip(cands, fps, latency):
        c["live_engine_25_faces"] = {"fps": {"mean": round(float(np.mean(f)), 1), "passes": f},
                                     "latency_ms": {"mean": round(float(np.mean(l)), 1), "passes": l}}
        print(f"{c['name']}: CNN {c['ms_per_face']} ms/face | live engine 25 faces "
              f"{c['live_engine_25_faces']['fps']['mean']} FPS (passes {f})", flush=True)
    with open(RESULT, "w") as f:
        json.dump(result, f, indent=2)
    write_markdown(result)


def write_markdown(result):
    cands = result["candidates"]
    names = [c["name"] for c in cands]
    lines = ["# Final candidates (made by `tools/models/final_candidates.py`, numbers only)", "",
             f"Temperatures (validation): {result['temperatures']}. Tuned versions: weights + bias tuned on VALIDATION "
             f"only, FER+ validation accuracy kept ≥ {result['fer_val_floor']}% (the live mix's own validation accuracy).",
             "", "| Candidate | v3 weight straight / turned | Bias (angry … surprise) |", "|---|---|---|"]
    for c in cands:
        w = f"{c['weights'][0]} / {c['weights'][1]}" if len(c["models"]) == 2 else "– (one model)"
        lines.append(f"| {c['name']} | {w} | " + (", ".join(f"{b:+.1f}" for b in c["bias"]) if c["bias"] else "none") + " |")
    lines += ["", "## Accuracy / macro-F1", "", "| Test set | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for t in cands[0]["tests"]:
        lines.append(f"| {t} | " + " | ".join(f"{c['tests'][t]['accuracy']}% / {c['tests'][t]['macro_f1']}%" for c in cands) + " |")
    lines.append("| **80% rule** (FER+ straight ≥ 80.0%) | " + " | ".join(
        "OK" if c["tests"]["FER+ straight 48 px"]["accuracy"] >= 80.0 else "**NO**" for c in cands) + " |")
    if "ms_per_face" in cands[0]:
        lines.append("| CNN ms per face (25 faces) | " + " | ".join(str(c["ms_per_face"]) for c in cands) + " |")
        lines.append("| **Live FPS, 25 faces** (real engine) | " + " | ".join(
            str(c["live_engine_25_faces"]["fps"]["mean"]) for c in cands) + " |")
        lines.append("| Latency ms (real engine) | " + " | ".join(
            str(c["live_engine_25_faces"]["latency_ms"]["mean"]) for c in cands) + " |")
    for t in ("FER+ straight 48 px", "RAF-DB straight 48 px", "KDEF straight", "KDEF 45 deg"):
        lines += ["", f"## Weak emotions F1 – {t}", "", "| Emotion | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
        for e in WATCH:
            lines.append(f"| {e} | " + " | ".join(str(c["tests"][t]["per_emotion_f1"][e]) for c in cands) + " |")
    with open(os.path.join(OUT, "final_candidates.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--part", choices=["accuracy", "fps"], required=True)
    args = parser.parse_args()
    accuracy_part() if args.part == "accuracy" else fps_part()


if __name__ == "__main__":
    main()
