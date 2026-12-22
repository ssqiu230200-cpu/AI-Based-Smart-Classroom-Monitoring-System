# ============================================================
# SMART CLASSROOM - Model upgrade Step 1: is the live classifier slower with the Step 1 switches ON?
# The real EmotionClassifier (v3 + v4b, mirror averaging) on 25 face boxes in a RANDOM-NOISE frame (no camera,
# no picture). Switches OFF and ON are timed in turns (5 rounds each), median of all calls.
#   python tools\speed\step1_speed.py          (about 1 minute)
# Output: results\model_v4c\step1_speed.json
# ============================================================

import json
import os
import sys
import time
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from models.classifier import EmotionClassifier
from tools.datasets.prepare_kdef import OUT

FACES, ROUNDS, CALLS = 25, 5, 20


def main():
    frame = np.random.default_rng(0).integers(0, 256, (480, 640, 3), dtype=np.uint8)     # noise, not a picture
    boxes = [(20 + (i % 5) * 120, 20 + (i // 5) * 90, 60, 60) for i in range(FACES)]
    yaws = [0.0 if i % 2 else 40.0 for i in range(FACES)]
    classifier = EmotionClassifier()
    for _ in range(5):
        classifier.predict(frame, boxes, yaws=yaws)                                   # warm-up
    times = {"off": [], "on": []}
    for _ in range(ROUNDS):
        for state in ("off", "on"):
            on = state == "on"
            with mock.patch.object(config, "ENSEMBLE_TUNED_WEIGHTS", on), \
                    mock.patch.object(config, "CLASS_BIAS_CALIBRATION", on):
                for _ in range(CALLS):
                    start = time.perf_counter()
                    classifier.predict(frame, boxes, yaws=yaws)
                    times[state].append((time.perf_counter() - start) * 1000)
    result = {"faces": FACES, "calls_each": ROUNDS * CALLS}
    for state, values in times.items():
        ms = float(np.median(values))
        result[state] = {"ms_25_faces": round(ms, 1), "ms_per_face": round(ms / FACES, 2),
                         "classifier_only_fps_25_faces": round(1000 / ms, 1)}
    result["difference_ms_25_faces"] = round(result["on"]["ms_25_faces"] - result["off"]["ms_25_faces"], 1)
    print(json.dumps(result, indent=2))
    with open(os.path.join(OUT, "step1_speed.json"), "w") as f:
        json.dump(result, f, indent=2)


if __name__ == "__main__":
    main()
