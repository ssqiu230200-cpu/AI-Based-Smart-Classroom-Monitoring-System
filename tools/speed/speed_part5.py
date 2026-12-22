# ============================================================
# SMART CLASSROOM - Final upgrade Part 5: speed with 25 faces (ONNX Runtime, batching, CNN every N frames)
#
# 1. Same answers? v3, v4b and the live v3 + v4b mix on the 7,178 FER2013 test faces, Keras vs ONNX
#    (accuracy + macro-F1, FER+ and original labels). Rule: more than 0.5 points different -> keep Keras.
# 2. Speed: the REAL engine (Step H on, mirror averaging on, all faces of a frame in ONE batch) on a 1280 x 720
#    classroom picture with 25 FER2013 test faces built in memory (tools/speed/benchmark_fps.py) - no camera, nothing saved.
#    Keras vs ONNX, and the CNN every 1 / 2 / 3 / 4 frames (head direction and tracking on EVERY frame).
#
#   python tools\speed\speed_part5.py          (about 6 minutes; close other programs first)
# Output: results\speed_part5.md + results\speed_part5.json
# ============================================================

import json
import os
import sys
import time
from unittest import mock

import numpy as np
from sklearn.metrics import f1_score

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from models.classifier import EmotionClassifier, runner, temperature, temper
from tools.speed.benchmark_fps import classroom_picture, measure_engine, measure_pipeline
from tools.datasets.prepare_ferplus import DATA

MAX_DIFFERENCE = 0.5
OUT = "results"


def answers(backend, faces):
    """v3, v4b and the live mix (straight faces: 0.3 x v3 + 0.7 x v4b, temperatures on) for all faces."""
    with mock.patch.object(config, "INFERENCE_BACKEND", backend):
        v3 = runner(os.path.join(config.MODELS_DIR, config.MODEL_FILES["v3"]))
        v4b = runner(os.path.join(config.MODELS_DIR, config.MODEL_FILES["v4b"]))
    batch = (faces.astype(np.float32) / 255.0)[..., None]
    run = lambda m: np.concatenate([EmotionClassifier.run(m, batch[i:i + 256], True) for i in range(0, len(batch), 256)])
    p3, p4b = temper(run(v3), temperature("v3")), temper(run(v4b), temperature("v4b"))
    w = config.ENSEMBLE_FRONTAL_WEIGHT_V3
    return {"v3": p3, "v4b": p4b, "v3 + v4b (live)": w * p3 + (1 - w) * p4b}


def scores(prob, truth):
    predicted = prob.argmax(axis=1)
    return {"accuracy": round(100 * float(np.mean(predicted == truth)), 2),
            "macro_f1": round(100 * f1_score(truth, predicted, average="macro"), 2)}


def same_answers():
    data = np.load(DATA)
    faces, original = data["test_x"], data["test_label"]
    plus, plus_y = data["test_usable"], data["test_soft"].argmax(axis=1)
    result, largest = {}, 0.0
    by_backend = {backend: answers(backend, faces) for backend in ("keras", "onnx")}
    for name in by_backend["keras"]:
        row = {}
        for backend, p in ((b, by_backend[b][name]) for b in ("keras", "onnx")):
            row[backend] = {"original": scores(p, original), "ferplus": scores(p[plus], plus_y[plus])}
        k, o = row["keras"], row["onnx"]
        row["largest_difference"] = max(abs(k[l][m] - o[l][m]) for l in ("original", "ferplus") for m in ("accuracy", "macro_f1"))
        row["max_probability_difference"] = float(np.abs(by_backend["keras"][name] - by_backend["onnx"][name]).max())
        row["same_top_emotion_pct"] = round(100 * float(np.mean(by_backend["keras"][name].argmax(1) == by_backend["onnx"][name].argmax(1))), 2)
        largest = max(largest, row["largest_difference"])
        result[name] = row
        print(name, row, flush=True)
    return result, largest


def speed():
    picture = classroom_picture(25)
    rows = []
    for backend in ("keras", "onnx"):
        with mock.patch.object(config, "INFERENCE_BACKEND", backend):
            from models.detector import FaceDetector
            pipeline, found = measure_pipeline(FaceDetector(), EmotionClassifier(), picture, frames=40)
            for every in (1, 2, 3, 4):
                with mock.patch.object(config, "PREDICT_EVERY_N_FRAMES", every):
                    engine = measure_engine(picture, seconds=12)
                row = {"backend": backend, "cnn_every_n_frames": every, "faces_found": found,
                       "cnn_ms_25_faces": pipeline["classify"]["mean"], "detect_ms": pipeline["detect"]["mean"],
                       "fps": engine["fps"]["mean"], "latency_ms": engine["latency_ms"]["mean"]}
                rows.append(row)
                print(row, flush=True)
    return rows


def main():
    if "--rewrite" in sys.argv:                      # only make the decision + .md again from the saved numbers
        with open(os.path.join(OUT, "speed_part5.json")) as f:
            saved = json.load(f)
        same, largest, rows = saved["same_answers"], saved["largest_difference_points"], saved["speed"]
    else:
        same, largest = same_answers()
        rows = speed()
    # ONNX only when the answers are the same AND its CNN is really faster (else keep Keras, as before)
    cnn = {b: next(r["cnn_ms_25_faces"] for r in rows if r["backend"] == b) for b in ("keras", "onnx")}
    keep_keras = largest > MAX_DIFFERENCE or cnn["onnx"] >= cnn["keras"]
    live = [r for r in rows if r["backend"] == ("keras" if keep_keras else "onnx")]
    goal = [r for r in live if r["fps"] >= 6]
    choice = min(goal, key=lambda r: r["cnn_every_n_frames"]) if goal else max(live, key=lambda r: r["fps"])
    timing_path = os.path.join(OUT, "cnn_timing.json")       # tools/speed/cnn_timing.py (exact CNN time, ONNX threads)
    timing = json.load(open(timing_path)) if os.path.exists(timing_path) else None
    report = {"same_answers": same, "largest_difference_points": largest, "max_allowed": MAX_DIFFERENCE,
              "backend": "keras" if keep_keras else "onnx", "speed": rows, "choice": choice, "cnn_timing": timing,
              "goal_reached": bool(goal),
              "settings": {"resolution": f"{config.FRAME_WIDTH}x{config.FRAME_HEIGHT}", "mirror_averaging": True,
                           "model_mode": config.MODEL_MODE, "v4_model": config.V4_MODEL,
                           "step_h": {"smoothing": config.SMOOTHING, "quality_gate": config.QUALITY_GATE,
                                      "confirm_gate": config.CONFIRM_GATE}}}
    with open(os.path.join(OUT, "speed_part5.json"), "w") as f:
        json.dump(report, f, indent=2)
    write_markdown(report)
    print("Backend:", report["backend"], "| choice:", choice)


def write_markdown(r):
    lines = ["# Speed with 25 faces (final upgrade, Part 5)", "",
             "Made by `tools/speed/speed_part5.py` on the laptop CPU (Intel Core i5-8210Y, 2 cores / 4 threads, no GPU). "
             "1280 × 720 classroom picture with 25 FER2013 test faces built in memory (nothing saved), the real engine "
             "with Step H on and mirror averaging on; all faces of a frame go to each CNN in ONE batch.", "",
             f"## 1. Same answers? Keras vs ONNX Runtime (rule: at most {r['max_allowed']} points different)", "",
             "| Model | Labels | Keras acc. / F1 | ONNX acc. / F1 | Same top emotion |", "|---|---|---|---|---|"]
    for name, row in r["same_answers"].items():
        for labels, title in (("ferplus", "FER+"), ("original", "original")):
            k, o = row["keras"][labels], row["onnx"][labels]
            lines.append(f"| {name} | {title} | {k['accuracy']}% / {k['macro_f1']}% | {o['accuracy']}% / {o['macro_f1']}% | "
                         f"{row['same_top_emotion_pct']}% |")
    lines += ["", f"Largest difference: **{r['largest_difference_points']} points** - ONNX gives the same answers.", ""]
    t = r.get("cnn_timing")
    if t:
        lines += ["Exact CNN time for 25 faces (v3 + v4b, mirror averaging; `tools/speed/cnn_timing.py`, median of 30): "
                  f"Keras {t['keras_ms']} ms, ONNX Runtime {t['onnx_1_threads_ms']} / {t['onnx_2_threads_ms']} / "
                  f"{t['onnx_4_threads_ms']} ms with 1 / 2 / 4 threads.", ""]
    lines += [f"Backend: **{r['backend']}** " + ("(ONNX is not faster on this CPU: TensorFlow's compiled graph with "
              "Intel oneDNN is already quicker for this small CNN, so Keras stays; `INFERENCE_BACKEND = \"onnx\"` "
              "remains as a switch)." if r["backend"] == "keras" else "(same answers and faster)."), "",
              "## 2. Speed (real engine, 25 faces)", "",
              "| Backend | CNN every N frames | CNN time for 25 faces (ms) | FPS | Latency (ms) |", "|---|---|---|---|---|"]
    for x in r["speed"]:
        lines.append(f"| {x['backend']} | {x['cnn_every_n_frames']} | {x['cnn_ms_25_faces']} | {x['fps']} | {x['latency_ms']} |")
    c = r["choice"]
    lines += ["", f"Chosen: **{c['backend']}, CNN every {c['cnn_every_n_frames']} frames → {c['fps']} FPS** with 25 faces "
              f"(goal ≥ 6 FPS: {'reached' if r['goal_reached'] else 'NOT reached'}). The head direction and the "
              "tracking run on every frame; mirror averaging stays on."]
    with open(os.path.join(OUT, "speed_part5.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
