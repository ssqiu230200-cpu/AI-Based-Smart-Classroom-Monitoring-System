# Tests for Step 3b of "Critical emotion capture": the best photo, quality checks and speed.
#  - the best frame of the 10 seconds is saved, not the first one (confidence x sharpness x size x frontal)
#  - blurry, too dark, too bright, too small and side faces are skipped (the next frames are tried)
#  - only one candidate crop per student in memory, cleared after the capture
#  - the camera loop never waits: the background worker's queue drops the newest crop when it is full
#  - the watcher is fast enough (the real FPS test: python tools\speed\capture_fps_test.py)
# Run from the project folder:  python -m unittest tests.test_capture_quality -v

import json
import os
import threading
import time
import unittest
from unittest import mock

import cv2
import numpy as np

import config
from core import capture_rules
from core.capture import CaptureWatcher, crop_face, frontal_score, photo_quality
from web import capture_service

SETTINGS = dict(capture_rules.DEFAULT_CAPTURE_SETTINGS)
BOX = (500, 200, 150, 150)
RNG = np.random.default_rng(1)
SHARP = RNG.integers(30, 225, (720, 1280, 3), dtype=np.uint8)             # lots of detail = sharp
SOFT = cv2.GaussianBlur(SHARP, (0, 0), 1.2)                                # still usable, less sharp
BLURRY = cv2.GaussianBlur(SHARP, (0, 0), 8)                                # far too blurry
DARK = (SHARP // 10).astype(np.uint8)
BRIGHT = np.clip(SHARP.astype(int) + 200, 0, 255).astype(np.uint8)
FRONT = [(550, 250), (600, 250), (575, 280), (555, 310), (595, 310)]       # nose in the middle of the eyes
SIDE = [(550, 250), (600, 250), (622, 280), (555, 310), (595, 310)]        # nose far to one side


def watcher():
    w = CaptureWatcher()
    w.reset({"settings": dict(SETTINGS), "priority": capture_rules.priority()})
    return w


def feed(w, seconds, frame_for, confidence_for=lambda t: 80, points=None, step=0.25):
    captures, t = [], 0.0
    while t <= seconds:
        student = {"id": "S01", "emotion": "sad", "confidence": confidence_for(t), "box": BOX}
        captures += w.update(1000 + t, [student], {"S01"}, frame_for(t), "lecture", {"S01": points} if points else None)
        t += step
    return captures


class TestBestPhoto(unittest.TestCase):
    def test_highest_confidence_wins(self):
        captures = feed(watcher(), 10, lambda t: SHARP, lambda t: 95 if 4 <= t < 5 else 70)
        self.assertEqual(len(captures), 1)
        self.assertAlmostEqual(captures[0]["confidence"], 0.95)

    def test_sharper_frame_wins(self):
        captures = feed(watcher(), 10, lambda t: SHARP if 6 <= t < 6.5 else SOFT)
        self.assertTrue(np.array_equal(captures[0]["crop"], crop_face(SHARP, BOX, 224, 60)))
        self.assertFalse(np.array_equal(captures[0]["crop"], crop_face(SOFT, BOX, 224, 60)))

    def test_memory_is_cleared_after_the_capture(self):
        w = watcher()
        feed(w, 12, lambda t: SHARP)
        self.assertEqual(w.candidates, {})                     # no crop stays in memory

    def test_bad_frames_are_skipped_and_good_ones_used(self):
        w = watcher()
        captures = feed(w, 12, lambda t: BLURRY if t < 8 else SHARP)
        self.assertEqual(len(captures), 1)                     # waited for a usable frame
        self.assertGreater(w.skipped["blurry"], 0)


class TestQualityChecks(unittest.TestCase):
    def crop(self, frame):
        return cv2.resize(frame[155:395, 455:695], (224, 224))

    def test_reasons(self):
        self.assertEqual(photo_quality(self.crop(BLURRY), BOX)[1], "blurry")
        self.assertEqual(photo_quality(self.crop(DARK), BOX)[1], "dark")
        self.assertEqual(photo_quality(self.crop(BRIGHT), BOX)[1], "bright")
        self.assertEqual(photo_quality(self.crop(SHARP), BOX, SIDE)[1], "side")
        quality, reason = photo_quality(self.crop(SHARP), BOX, FRONT)
        self.assertIsNone(reason)
        self.assertGreater(quality, photo_quality(self.crop(SOFT), BOX, FRONT)[0])

    def test_never_captured_when_always_bad(self):
        for frame, reason in ((BLURRY, "blurry"), (DARK, "dark"), (BRIGHT, "bright")):
            w = watcher()
            self.assertEqual(feed(w, 30, lambda t: frame), [], reason)
            self.assertGreater(w.skipped[reason], 0, reason)
        w = watcher()
        self.assertEqual(feed(w, 30, lambda t: SHARP, points=SIDE), [])
        self.assertGreater(w.skipped["side"], 0)

    def test_frontal_score(self):
        self.assertEqual(frontal_score(None, 150), 1.0)                     # Haar: no points
        self.assertAlmostEqual(frontal_score(FRONT, 150), 1.0)
        self.assertIsNone(frontal_score(SIDE, 150))
        profile = [(570, 250), (575, 250), (580, 280), (555, 310), (595, 310)]
        self.assertIsNone(frontal_score(profile, 150))                      # eyes on top of each other

    def test_small_face_skipped(self):
        w = watcher()
        student = {"id": "S01", "emotion": "sad", "confidence": 80, "box": (500, 200, 50, 50)}
        for second in range(20):
            self.assertEqual(w.update(1000 + second, [student], {"S01"}, SHARP, "lecture"), [])
        self.assertGreater(w.skipped["small"], 0)


class TestSpeed(unittest.TestCase):
    def test_watcher_is_fast(self):
        """10 critical students on a 1280x720 frame: on average well under 5 ms per frame
        (5 ms at 10 FPS would be 0.5 FPS)."""
        w = watcher()
        students = [{"id": f"S{i:02d}", "emotion": "sad", "confidence": 80, "box": (40 + i * 120, 200, 110, 110)}
                    for i in range(10)]
        visible = {s["id"] for s in students}
        start = time.perf_counter()
        for frame_number in range(90):
            w.update(1000 + frame_number * 0.1, students, visible, SHARP, "lecture")
        self.assertLess((time.perf_counter() - start) / 90 * 1000, 5)

    def test_real_fps_result_if_measured(self):
        path = os.path.join(config.BASE_DIR, "results", "capture_fps.json")
        if not os.path.exists(path):
            self.skipTest("run python tools\\speed\\capture_fps_test.py first")
        with open(path, encoding="utf-8") as f:
            result = json.load(f)
        self.assertLess(result["difference"], 0.5)
        self.assertEqual(result["captures_taken"], result["captures_saved"] + result["dropped_full_queue"])


class TestWorker(unittest.TestCase):
    def test_full_queue_drops_the_newest_and_never_blocks(self):
        release, saved = threading.Event(), []

        def slow_save(lesson_id, teacher_id, class_id, capture):
            release.wait(5)                                 # the disk is "busy"
            saved.append(capture["anon_id"])

        worker = capture_service.CaptureWorker(size=2)
        with mock.patch.object(capture_service, "save_capture", slow_save):
            times = []
            for number in range(1, 7):
                start = time.perf_counter()
                worker.submit(1, None, None, {"anon_id": f"S0{number}"})
                times.append(time.perf_counter() - start)
                time.sleep(0.02)                            # the worker takes the first one
            release.set()
            worker.wait()
        self.assertLess(max(times), 0.05)                   # the camera loop never waited
        self.assertEqual(saved, ["S01", "S02", "S03"])     # the oldest are kept ...
        self.assertEqual(worker.dropped, 3)                 # ... the newest were dropped


if __name__ == "__main__":
    unittest.main()
