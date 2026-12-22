# ============================================================
# SMART CLASSROOM - Final upgrade Part 1: does tiled detection find more SMALL faces? (no camera needed)
#
# Still pictures built in memory (1280 x 720, like the camera): 25 FER2013 TEST faces (public data) in a grid,
# each face `size` pixels wide. Every FER2013 crop is first given a plain border (like the face test in
# tools/models/model_report.py), so YuNet sees a whole "head" and not only a tightly cut face.
# For every size: faces found by YuNet on the whole picture vs whole picture + 2 x 2 enlarged parts (tiles),
# and the time per picture. SIMULATED pictures - the real room is measured with tools/camera_test.py.
#
#   python tools\camera\tiled_detection_test.py        (about 2 minutes)
# Output: results\tiled_detection.json
# ============================================================

import glob
import json
import os
import random
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from models.detector import FaceDetector, overlap

SIZES = [20, 24, 28, 32, 36, 48]
FACES, PICTURES = 25, 4
OUTPUT = os.path.join("results", "tiled_detection.json")


def framed(face):
    """A FER2013 crop enlarged to 192 px with a 64 px plain border (320 px): face 60% of the picture width."""
    big = cv2.resize(face, (192, 192), interpolation=cv2.INTER_CUBIC)
    return cv2.copyMakeBorder(big, 64, 64, 64, 64, cv2.BORDER_CONSTANT, value=128)


def classroom(faces, size, width=1280, height=720):
    """A picture with the faces in a 5 x 5 grid, each face `size` px wide. Returns the picture and the true boxes."""
    picture = np.full((height, width), 110, np.uint8)
    outer = round(size * 320 / 192)
    boxes = []
    for i, face in enumerate(faces):
        row, column = divmod(i, 5)
        x = 80 + column * (width - 160) // 5
        y = 40 + row * (height - 80) // 5
        picture[y:y + outer, x:x + outer] = cv2.resize(framed(face), (outer, outer), interpolation=cv2.INTER_AREA)
        inner = round(outer * 64 / 320)
        boxes.append((x + inner, y + inner, size, size))
    return cv2.cvtColor(picture, cv2.COLOR_GRAY2BGR), boxes


def found_share(detector, picture, boxes):
    start = time.perf_counter()
    detected = detector.detect(picture)
    took = (time.perf_counter() - start) * 1000
    hits = sum(any(overlap(truth, face) > 0.3 for face in detected) for truth in boxes)
    return hits, took


def main():
    random.seed(0)
    paths = random.sample(glob.glob(os.path.join("dataset", "FER2013", "test", "*", "*.jpg")), FACES * PICTURES)
    faces = [cv2.imread(p, cv2.IMREAD_GRAYSCALE) for p in paths]
    detector = FaceDetector("yunet")
    report = {"pictures": PICTURES, "faces_per_picture": FACES, "resolution": "1280x720", "rows": []}
    for size in SIZES:
        row = {"size": size}
        for tiled in (False, True):
            config.TILED_DETECTION = tiled
            hits, times = 0, []
            for p in range(PICTURES):
                picture, boxes = classroom(faces[p * FACES:(p + 1) * FACES], size)
                found, took = found_share(detector, picture, boxes)
                hits, times = hits + found, times + [took]
            row["tiles" if tiled else "whole"] = {"found_pct": round(100 * hits / (FACES * PICTURES), 1),
                                                  "ms": round(float(np.mean(times)))}
        config.TILED_DETECTION = False
        report["rows"].append(row)
        print(f"{size} px: whole picture {row['whole']['found_pct']}% ({row['whole']['ms']} ms) · "
              f"with tiles {row['tiles']['found_pct']}% ({row['tiles']['ms']} ms)")
    with open(OUTPUT, "w") as f:
        json.dump(report, f, indent=2)
    print(f"Saved {OUTPUT}")


if __name__ == "__main__":
    main()
