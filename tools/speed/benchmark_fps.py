# ============================================================
# SMART CLASSROOM - Chapter 4: speed test (FPS + latency)
# Measures how fast the system works with 1, 5, 10 and 20 faces.
# The "classroom pictures" are built IN MEMORY from FER2013 test faces
# placed on a 1280x720 background - no camera needed, nothing saved.
#
#   python tools\speed\benchmark_fps.py              (test pictures, ~2 minutes)
#   python tools\speed\benchmark_fps.py --camera     (also 20 s on the real webcam)
# Best when nothing else is using the CPU (close other programs).
# Output: results\benchmark.json  (used by tools\evaluation\chapter4_report.py)
# ============================================================

import argparse
import glob
import json
import os
import platform
import random
import sys
import time

import cv2
import numpy as np

# Lets this script find config.py and core/ in the project folder
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from core import engine as engine_module
from models.classifier import EmotionClassifier
from models.detector import FaceDetector
from core.engagement import student_state, update_student
from core.engine import CameraEngine, draw_student, encode_jpeg
from core.tracker import CentroidTracker

FACE_COUNTS = [1, 10, 25]
OUTPUT = os.path.join("results", "benchmark.json")


def classroom_picture(face_count, seed=0):
    """A 1280x720 picture with face_count FER test faces in a grid (memory only)."""
    random.seed(seed)
    paths = random.sample(glob.glob(os.path.join("dataset", "FER2013", "test", "happy", "*.jpg"))
                          + glob.glob(os.path.join("dataset", "FER2013", "test", "neutral", "*.jpg")), face_count)
    canvas = np.full((config.FRAME_HEIGHT, config.FRAME_WIDTH, 3), 90, np.uint8)
    columns = min(face_count, 5)
    rows = (face_count + columns - 1) // columns
    size = min(150, config.FRAME_HEIGHT // rows - 30)
    for i, path in enumerate(paths):
        row, column = divmod(i, columns)
        face = cv2.resize(cv2.imread(path), (size, size))
        x = 60 + column * (config.FRAME_WIDTH - 120) // columns
        y = 20 + row * (config.FRAME_HEIGHT - 40) // rows
        canvas[y:y + size, x:x + size] = face
    return canvas


def summary(values):
    values = np.array(values)
    return {"mean": round(float(values.mean()), 1), "median": round(float(np.median(values)), 1),
            "p95": round(float(np.percentile(values, 95)), 1)}


def measure_pipeline(detector, classifier, picture, frames=60):
    """Runs every part of one frame and times it. The CNN runs on EVERY frame here (worst case)."""
    tracker = CentroidTracker()
    times = {"detect": [], "classify": [], "track_draw_encode": [], "total": []}
    found = []
    for _ in range(frames + 5):
        frame = picture.copy()
        start = time.perf_counter()
        faces = detector.detect(frame)
        after_detect = time.perf_counter()
        probabilities = classifier.predict(frame, faces)
        after_classify = time.perf_counter()
        tracks = tracker.update(faces)
        for track, p in zip(tracks, probabilities):
            update_student(track, p)
        for state in [student_state(t) for t in tracks if t.history]:
            draw_student(frame, state, True)
        encode_jpeg(frame)
        end = time.perf_counter()
        times["detect"].append((after_detect - start) * 1000)
        times["classify"].append((after_classify - after_detect) * 1000)
        times["track_draw_encode"].append((end - after_classify) * 1000)
        times["total"].append((end - start) * 1000)
        found.append(len(faces))
    # The first 5 frames are a warm-up and are not counted
    return {key: summary(values[5:]) for key, values in times.items()}, round(float(np.mean(found[5:])), 1)


class PictureCamera:
    """Pretends to be a webcam that always shows the same picture (for the engine test)."""
    def __init__(self, picture):
        self.picture = picture

    def isOpened(self):
        return True

    def read(self):
        time.sleep(1 / 30)               # a real webcam delivers about 30 pictures per second
        return True, self.picture.copy()

    def release(self):
        pass


def measure_engine(picture, seconds=12):
    """Runs the REAL engine (as used by the dashboard) on the picture and reads its own FPS/latency."""
    engine_module.open_camera = lambda index: PictureCamera(picture)
    engine = CameraEngine()
    engine.start_session()
    time.sleep(3)                                            # warm-up
    fps, latency = [], []
    for _ in range(seconds):
        time.sleep(1)
        snap = engine.snapshot()
        fps.append(snap["camera"]["fps"])
        latency.append(snap["latency_ms"])
    engine.stop_session()
    return {"fps": summary(fps), "latency_ms": summary(latency)}


def measure_webcam(seconds=20):
    print(f"Webcam test: sit in front of the camera for {seconds} seconds...")
    engine = CameraEngine()
    engine.start_session()
    time.sleep(4)
    fps, latency, faces = [], [], []
    for _ in range(seconds):
        time.sleep(1)
        snap = engine.snapshot()
        fps.append(snap["camera"]["fps"])
        latency.append(snap["latency_ms"])
        faces.append(snap["stats"]["total"])
    engine.stop_session()
    return {"fps": summary(fps), "latency_ms": summary(latency), "faces": summary(faces),
            "resolution": snap["camera"]["resolution"]}


def main():
    parser = argparse.ArgumentParser(description="Measure FPS and latency for Chapter 4.")
    parser.add_argument("--camera", action="store_true", help="also measure 20 s on the real webcam")
    parser.add_argument("--frames", type=int, default=60)
    parser.add_argument("--out", default=OUTPUT, help="where to save (default: results\\benchmark.json for Chapter 4)")
    args = parser.parse_args()

    print("Loading the model and face detector...")
    detector = FaceDetector()
    classifier = EmotionClassifier()
    report = {
        "computer": {"processor": platform.processor(), "cores": os.cpu_count(), "system": platform.platform()},
        "settings": {"resolution": f"{config.FRAME_WIDTH}x{config.FRAME_HEIGHT}", "detector": config.FACE_DETECTOR,
                     "model": os.path.basename(config.MODEL_PATH), "mirror_averaging": config.MIRROR_AVERAGING,
                     "cnn_every_n_frames": config.PREDICT_EVERY_N_FRAMES},
        "pipeline": [],
        "engine": [],
    }

    for count in FACE_COUNTS:
        picture = classroom_picture(count)
        times, found = measure_pipeline(detector, classifier, picture, args.frames)
        report["pipeline"].append({"faces": count, "faces_found": found, **times,
                                   "fps_every_frame_cnn": round(1000 / times["total"]["mean"], 1),
                                   "cnn_ms_per_face": round(times["classify"]["mean"] / max(found, 1), 1)})
        print(f"{count:2} faces (found {found}): total {times['total']['mean']} ms "
              f"(detect {times['detect']['mean']}, CNN {times['classify']['mean']}) "
              f"-> {1000 / times['total']['mean']:.1f} FPS")

    for count in FACE_COUNTS:
        result = measure_engine(classroom_picture(count))
        report["engine"].append({"faces": count, **result})
        print(f"Engine with {count:2} faces: {result['fps']['mean']} FPS, latency {result['latency_ms']['mean']} ms")

    if args.camera:
        report["webcam"] = measure_webcam()
        print("Webcam:", report["webcam"])

    report["settings"]["live_model_set"] = config.LIVE_MODEL_SET
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(report, f, indent=2)
    print(f"\nSaved {args.out}")


if __name__ == "__main__":
    main()
