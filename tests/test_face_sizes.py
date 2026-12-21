# Tests for the two face sizes (Step F decision):
#  - faces from MIN_FACE_SIZE_COUNT (20 px): the student is counted, head direction only
#  - faces from MIN_FACE_SIZE_EMOTION (36 px): the emotion is read too
#  - the number of "too small for emotion" faces is in the class numbers, the per-second record and "Why?"
#  - without a head direction (all switches off, or Haar without face points) everything works as before
# These tests check the behaviour with FAR_FACE_EMOTION off (Part 3 switched off); far faces: tests/test_far_faces.py
# Run from the project folder:  python -m unittest tests.test_face_sizes -v

import json
import os
import unittest
from unittest import mock

import numpy as np

import config
from core import explain, head_pose
from models.detector import FaceDetector
from core.engagement import EMOTIONS, class_stats, student_state, update_student
from core.engine import timeline_record
from core.tracker import Track
from tests.test_multi_cue import project

HEAD_ON = dict(MODEL_MODE="ensemble_pose", HEAD_POSE=True, ENGAGEMENT_MODEL="emotion_only", SIDE_FACE_SKIP=False,
               MIN_FACE_SIZE_COUNT=20, MIN_FACE_SIZE_EMOTION=36, SIDE_FACE_YAW=45, FAR_FACE_EMOTION=False)
ALL_OFF = dict(HEAD_ON, MODEL_MODE="v3", HEAD_POSE=False)


def sad():
    return np.eye(len(EMOTIONS))[EMOTIONS.index("sad")]


def student(size, frames=5, with_points=True):
    """A student whose face is `size` pixels, looking at the board; the CNN says 'sad' when it is asked."""
    track = Track(1, (100, 100, size, size))
    for _ in range(frames):
        if head_pose.enabled() and with_points:
            head_pose.observe(track, project(0, 0))
        update_student(track, None if head_pose.too_small(track) else sad())
    return track


class TestSettings(unittest.TestCase):
    def test_two_settings(self):
        self.assertEqual((config.MIN_FACE_SIZE_COUNT, config.MIN_FACE_SIZE_EMOTION), (20, 36))
        self.assertEqual(config.MIN_FACE_SIZE, config.MIN_FACE_SIZE_COUNT)          # older name, same value

    def test_faces_under_20_px_are_not_counted(self):
        self.assertFalse(FaceDetector._big_enough((0, 0, 19, 30, 1.0)))
        self.assertTrue(FaceDetector._big_enough((0, 0, 20, 20, 1.0)))


class TestTwoSizes(unittest.TestCase):
    def test_small_face_counted_with_head_only(self):
        with mock.patch.multiple(config, **HEAD_ON):
            track = student(28)
            state = student_state(track)
            self.assertEqual(len(track.history), 0)                 # my CNN's answer was never used
            self.assertTrue(state["too_small"])
            self.assertIsNone(state["emotion"])
            self.assertEqual((state["head"], state["level"]), ("facing", "High"))   # from the head direction

    def test_big_face_emotion_read(self):
        with mock.patch.multiple(config, **HEAD_ON):
            state = student_state(student(48))
            self.assertFalse(state["too_small"])
            self.assertEqual((state["emotion"], state["level"]), ("sad", "Low"))

    def test_exactly_36_px_reads_the_emotion(self):
        with mock.patch.multiple(config, **HEAD_ON):
            self.assertEqual(student_state(student(36))["emotion"], "sad")
            self.assertIsNone(student_state(student(35))["emotion"])

    def test_counts_in_class_numbers_and_records(self):
        with mock.patch.multiple(config, **HEAD_ON):
            states = [student_state(student(size)) for size in (24, 30, 48, 60)]
            for number, state in enumerate(states):
                state["id"] = f"S{number + 1:02d}"
            stats = class_stats(states)
            self.assertEqual((stats["total"], stats["too_small"], stats["not_readable"]), (4, 2, 2))
            self.assertEqual(sum(stats["emotion_counts"].values()), 2)   # only the two big faces have an emotion
            record = timeline_record(1000.0, stats)
            self.assertEqual(record["too_small"], 2)
            numbers = explain.reason_numbers([dict(record, time=1000.0 - i) for i in range(10)], 1000.0)
            self.assertEqual(numbers["too_small_pct"], 50.0)


class TestAsBefore(unittest.TestCase):
    def test_all_switches_off_small_face_still_reads_emotion(self):
        with mock.patch.multiple(config, **ALL_OFF):
            state = student_state(student(28))
            self.assertEqual(state["emotion"], "sad")
            self.assertNotIn("too_small", state)
            self.assertNotIn("too_small", class_stats([state]))

    def test_no_face_points_small_face_still_reads_emotion(self):
        with mock.patch.multiple(config, **HEAD_ON):          # e.g. Haar Cascade: no head direction for this face
            state = student_state(student(28, with_points=False))
            self.assertEqual(state["emotion"], "sad")
            self.assertFalse(state["too_small"])


class TestTexts(unittest.TestCase):
    def test_three_languages(self):
        for lang in ("en", "ckb", "ms"):
            with open(os.path.join(config.BASE_DIR, "translations", f"{lang}.json"), encoding="utf-8") as f:
                texts = json.load(f)
            for key in ("live.too_small_n", "live.too_small_for_emotion", "explain.size_row", "explain.too_small_pct"):
                self.assertIn(key, texts, (lang, key))


if __name__ == "__main__":
    unittest.main()
