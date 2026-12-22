# ============================================================
# SMART CLASSROOM - Upgrade Step A: speed with the multi-cue parts OFF vs ON
# Runs the REAL camera engine (as the dashboard uses it) on classroom pictures with 1, 10 and 25
# FER2013 test faces, built in memory (tools/speed/benchmark_fps.py). Nothing is saved except the numbers.
#   OFF = as before (emotion only)
#   ON  = head direction + multi_cue + side-face rule + face alignment
#
#   python tools\speed\benchmark_multicue.py         (about 2 minutes)
# Output: results\multicue_fps.json
# ============================================================

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from tools.speed.benchmark_fps import FACE_COUNTS, classroom_picture, measure_engine

OUTPUT = os.path.join("results", "multicue_fps.json")
MODES = {
    "off": {"HEAD_POSE": False, "ENGAGEMENT_MODEL": "emotion_only", "SIDE_FACE_SKIP": False, "FACE_ALIGNMENT": False},
    "on": {"HEAD_POSE": True, "ENGAGEMENT_MODEL": "multi_cue", "SIDE_FACE_SKIP": True, "FACE_ALIGNMENT": True},
}


def main():
    report = {"settings": {"resolution": f"{config.FRAME_WIDTH}x{config.FRAME_HEIGHT}",
                           "detector": config.FACE_DETECTOR, "model": os.path.basename(config.MODEL_PATH),
                           "cnn_every_n_frames": config.PREDICT_EVERY_N_FRAMES},
              "rows": []}
    for count in FACE_COUNTS:
        picture = classroom_picture(count)
        row = {"faces": count}
        for mode, switches in MODES.items():
            for name, value in switches.items():
                setattr(config, name, value)
            result = measure_engine(picture)
            row[mode] = {"fps": result["fps"]["mean"], "latency_ms": result["latency_ms"]["mean"]}
        report["rows"].append(row)
        print(f"{count:2} faces: OFF {row['off']['fps']} FPS / {row['off']['latency_ms']} ms   "
              f"ON {row['on']['fps']} FPS / {row['on']['latency_ms']} ms")
    os.makedirs("results", exist_ok=True)
    with open(OUTPUT, "w") as f:
        json.dump(report, f, indent=2)
    print(f"Saved {OUTPUT}")


if __name__ == "__main__":
    main()
