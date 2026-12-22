# ============================================================
# SMART CLASSROOM - Final upgrade Part 5: exact CNN time for 25 faces (v3 + v4b, mirror averaging = 50 pictures each)
# Keras (compiled tf.function) vs ONNX Runtime with 1 / 2 / 4 threads. Random 48 x 48 batches (no picture needed).
#   python tools\speed\cnn_timing.py           (about 1 minute)
# Output: results\cnn_timing.json
# ============================================================

import json
import os
import sys
import time
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from models.classifier import EmotionClassifier, OnnxModel, runner

FACES, REPEATS = 25, 30


def timed(models, batch):
    for _ in range(3):                                         # warm-up
        for m in models:
            EmotionClassifier.run(m, batch, True)
    times = []
    for _ in range(REPEATS):
        start = time.perf_counter()
        for m in models:
            EmotionClassifier.run(m, batch, True)
        times.append((time.perf_counter() - start) * 1000)
    return round(float(np.median(times)), 1)


def onnx_models(threads):
    import onnxruntime
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = threads
    options.inter_op_num_threads = 1
    options.graph_optimization_level = onnxruntime.GraphOptimizationLevel.ORT_ENABLE_ALL
    models = []
    for name in ("v3", "v4b"):
        model = OnnxModel.__new__(OnnxModel)
        model.session = onnxruntime.InferenceSession(os.path.join(config.MODELS_DIR, config.ONNX_FILES[name]), options,
                                                     providers=["CPUExecutionProvider"])
        model.input = model.session.get_inputs()[0].name
        models.append(model)
    return models


def main():
    batch = np.random.default_rng(0).random((FACES, 48, 48, 1)).astype(np.float32)
    with mock.patch.object(config, "INFERENCE_BACKEND", "keras"):
        keras = [runner(os.path.join(config.MODELS_DIR, config.MODEL_FILES[n])) for n in ("v3", "v4b")]
    result = {"faces": FACES, "keras_ms": timed(keras, batch)}
    print("keras:", result["keras_ms"], "ms", flush=True)
    for threads in (1, 2, 4):
        result[f"onnx_{threads}_threads_ms"] = timed(onnx_models(threads), batch)
        print(f"onnx {threads} threads:", result[f"onnx_{threads}_threads_ms"], "ms", flush=True)
    with open(os.path.join("results", "cnn_timing.json"), "w") as f:
        json.dump(result, f, indent=2)


if __name__ == "__main__":
    main()
