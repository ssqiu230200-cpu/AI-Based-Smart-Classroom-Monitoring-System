# ============================================================
# SMART CLASSROOM - Critical emotion capture: FPS with the capture ON vs OFF (Step 3b)
#
# Runs the same steps as the camera loop (YuNet -> tracker -> my CNN every 3rd frame -> boxes -> JPEG)
# on a 1280x720 classroom picture made IN MEMORY from FER2013 test faces of critical emotions
# (sad / fear / angry), alternately without and with the capture watcher + background worker.
# Goal: the capture costs less than 0.5 FPS.
#
# Nothing touches the real database or .env: the captures go into a temporary test database
# (deleted at the end) with a temporary key. No picture is written as a file.
#
#   python tools\speed\capture_fps_test.py            (about 2 minutes)
# Output: results\capture_fps.json
# ============================================================

import glob
import json
import os
import random
import shutil
import sys
import tempfile
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config                                                       # noqa: E402

FACES = 10
ROUND_SECONDS = 20
PAIRS = 3                       # 3 x (off, on)
OUTPUT = os.path.join(config.BASE_DIR, "results", "capture_fps.json")


def classroom_picture(face_count, seed=1):
    """1280x720 picture with FER test faces of critical emotions in a grid (memory only)."""
    random.seed(seed)
    paths = []
    for emotion in ("sad", "fear", "angry"):
        paths += glob.glob(os.path.join(config.BASE_DIR, "dataset", "FER2013", "test", emotion, "*.jpg"))
    paths = random.sample(paths, face_count)
    canvas = np.full((config.FRAME_HEIGHT, config.FRAME_WIDTH, 3), 90, np.uint8)
    columns = min(face_count, 5)
    rows = (face_count + columns - 1) // columns
    size = min(150, config.FRAME_HEIGHT // rows - 30)
    for i, path in enumerate(paths):
        row, column = divmod(i, columns)
        face = cv2.resize(cv2.imread(path), (size, size), interpolation=cv2.INTER_CUBIC)
        x = 60 + column * (config.FRAME_WIDTH - 120) // columns
        y = 20 + row * (config.FRAME_HEIGHT - 40) // rows
        canvas[y:y + size, x:x + size] = face
    return canvas


def run_round(picture, detector, classifier, capture_on, worker, lesson, plan):
    """One round of the camera loop for ROUND_SECONDS. Returns frames per second."""
    from core.capture import CaptureWatcher
    from core.engagement import student_state, update_student
    from core.engine import draw_student, encode_jpeg
    from core.tracker import CentroidTracker
    tracker, watcher = CentroidTracker(), CaptureWatcher()
    watcher.reset(plan if capture_on else None)
    frames, start = 0, time.perf_counter()
    while time.perf_counter() - start < ROUND_SECONDS:
        frame = picture.copy()                       # like a new camera picture
        frames += 1
        faces = detector.detect(frame)
        tracks = tracker.update(faces)
        if frames % config.PREDICT_EVERY_N_FRAMES == 0 or any(not t.history for t in tracks):
            moment = time.time()
            for track, probabilities in zip(tracks, classifier.predict(frame, faces)):
                update_student(track, probabilities, now=moment)
        students = [student_state(t) for t in tracker.tracks if t.history]
        visible = {t.id for t in tracks}
        if watcher.active:
            points = {t.id: p for t, p in zip(tracks, detector.last_landmarks)}
            # Part 2 "reads" rule: each face's newest CNN read, as the engine gives it (None = the old rule)
            reads = ({t.id: {"time": getattr(t, "ema_time", None), "probs": t.history[-1], "yaw": None}
                      for t in tracks if t.history} if config.CAPTURE_RULE == "reads" else None)
            for capture in watcher.update(time.time(), students, visible, frame, "lecture", points, reads):
                worker.submit(lesson, None, None, capture)
        for state in students:
            draw_student(frame, state, True)
        encode_jpeg(frame)
    return frames / (time.perf_counter() - start), watcher.count, dict(watcher.skipped)


def main():
    global OUTPUT
    # Part 2: --rule seconds (old rule) or reads (new rule), --out another file (the old result is kept)
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--rule", choices=("seconds", "reads"), default=config.CAPTURE_RULE)
    parser.add_argument("--out", default=OUTPUT)
    args = parser.parse_args()
    config.CAPTURE_RULE = args.rule
    OUTPUT = args.out
    folder = tempfile.mkdtemp(prefix="sc_capture_fps_")
    config.DATABASE_PATH = os.path.join(folder, "test.db")
    config.ENV_PATH = os.path.join(folder, ".env")          # the temporary key goes here, never into .env
    from cryptography.fernet import Fernet
    os.environ["CAPTURE_KEY"] = Fernet.generate_key().decode()
    config.CAPTURE_CRITICAL = True
    from core import capture_rules
    from models.classifier import EmotionClassifier
    from models.detector import FaceDetector
    from web import capture_service, capture_store
    from database import db
    try:
        db.init_db()
        lesson = db.start_session(time.time(), "FPS test", False)
        capture_store.record_consent(lesson, None, True)
        # Many captures on purpose (worst case): every 3 s per face, lower confidence limit
        settings = {**capture_rules.DEFAULT_CAPTURE_SETTINGS, "min_seconds": 3, "min_confidence": 0.40,
                    "once_per_emotion": False}
        db.save_capture_settings(settings)
        plan = {"settings": settings, "priority": capture_store.get_priority()}
        picture = classroom_picture(FACES)
        detector, classifier = FaceDetector(), EmotionClassifier()
        run_round(picture, detector, classifier, False, None, lesson, plan)     # warm-up (not counted)
        results = {"off": [], "on": []}
        captured, skipped = 0, {}
        for capture_on in (False, True) * PAIRS:            # alternating, so CPU heat / background work is fair
            fps, count, why = run_round(picture, detector, classifier, capture_on, capture_service.WORKER, lesson, plan)
            results["on" if capture_on else "off"].append(round(fps, 2))
            captured += count
            for reason, n in why.items():
                skipped[reason] = skipped.get(reason, 0) + n
            print(f"capture {'ON ' if capture_on else 'OFF'}: {fps:.2f} FPS")
        capture_service.WORKER.wait()
        saved = len(capture_store.list_captures(lesson_id=lesson))
        off, on = np.mean(results["off"]), np.mean(results["on"])
        summary = {"faces": FACES, "round_seconds": ROUND_SECONDS, "fps_off": round(float(off), 2),
                   "fps_on": round(float(on), 2), "difference": round(float(off - on), 2),
                   "rounds": results, "captures_taken": captured, "captures_saved": saved,
                   "dropped_full_queue": capture_service.WORKER.dropped, "skipped_frames": skipped,
                   "goal": "difference < 0.5 FPS", "passed": bool(off - on < 0.5), "rule": config.CAPTURE_RULE}
        os.makedirs(os.path.dirname(OUTPUT), exist_ok=True)
        with open(OUTPUT, "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=1)
        print(json.dumps(summary, indent=1))
    finally:
        shutil.rmtree(folder, ignore_errors=True)            # the test database with the test photos


if __name__ == "__main__":
    main()
