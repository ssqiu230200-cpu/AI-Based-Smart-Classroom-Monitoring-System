# Tests for side faces (2026-11-22): a face turned more than 45 degrees shows its emotion with "?" (uncertain),
# counts with lower weight in the class numbers and is NEVER used for capture. Below 45 degrees: always shown.
# Run from the project folder:  python -m unittest tests.test_side_faces -v

import json
import os
import unittest
from unittest import mock

import numpy as np

import config
from core import head_pose
from core.capture import CaptureWatcher
from core.engagement import EMOTIONS, class_stats, student_state, update_student
from core.engine import draw_student, public_student
from core.tracker import Track
from tests.test_capture_moment import SHARP, plan, probs


def track_turned(yaw, emotion="sad", confidence=0.8, number=1):
    track = Track(number, (400, 200, 160, 160))
    for _ in range(5):
        track.head.append((yaw, 0.0))
        update_student(track, probs(emotion, confidence), now=None)
    return track


class TestSideFaces(unittest.TestCase):
    def test_below_45_always_shows_the_emotion(self):
        for yaw in (0, 20, 35, 44):
            state = student_state(track_turned(yaw))
            self.assertEqual(state["emotion"], "sad", yaw)
            self.assertFalse(state.get("side_emotion", False), yaw)

    def test_side_face_shows_emotion_with_question_mark(self):
        with mock.patch.object(config, "SIDE_FACE_EMOTION", "uncertain"):
            state = student_state(track_turned(70))
        self.assertEqual(state["emotion"], "sad")
        self.assertTrue(state["side_emotion"])
        self.assertEqual(state["head"], "side")                      # "Looking away"
        self.assertTrue(public_student(state)["uncertain"])
        frame = SHARP.copy()
        with mock.patch("cv2.putText") as put:
            draw_student(frame, state, True)
        self.assertEqual(put.call_args[0][1], "S01 Sad?")

    def test_hidden_is_the_old_way(self):
        with mock.patch.object(config, "SIDE_FACE_EMOTION", "hidden"):
            state = student_state(track_turned(70))
        self.assertIsNone(state["emotion"])
        self.assertFalse(state["emotion_readable"])

    def test_side_face_counts_half(self):
        with mock.patch.object(config, "SIDE_FACE_EMOTION", "uncertain"):
            front = student_state(track_turned(0, "happy", number=1))        # High
            side = student_state(track_turned(70, "sad", number=2))          # Low, but uncertain
        self.assertEqual(side["weight"], config.SIDE_FACE_WEIGHT)
        stats = class_stats([front, side])
        # weighted: Low = 0.5 of 1.5 -> 33%, not 50%
        self.assertAlmostEqual(stats["low_share_pct"], 100 * 0.5 / 1.5, places=3)

    def test_side_reads_never_count_for_capture(self):
        with mock.patch.object(config, "CAPTURE_RULE", "reads"):
            w = CaptureWatcher()
            w.reset(plan())
            captures = []
            for i in range(6):                                           # 3 s of "sad" on a face turned 70 deg
                now = 1000 + i * 0.5
                student = {"id": "S01", "box": (400, 200, 160, 160), "emotion": "sad", "confidence": 90}
                captures += w.update(now, [student], {"S01"}, SHARP, "lecture", None,
                                     {"S01": {"time": now, "probs": probs("sad", 0.9), "yaw": 70}})
            self.assertEqual(captures, [])
            self.assertEqual(w.status()["why_not"]["reason"], "turned")
            self.assertEqual(len(w.reads.get("S01", [])), 0)             # not even 1 of the 3 reads

    def test_kdef_profile_result_saved(self):
        path = os.path.join(config.BASE_DIR, "results", "side_faces", "kdef_profile.json")
        if not os.path.exists(path):
            self.skipTest("run tools\\datasets\\kdef_profile_test.py first")
        groups = json.load(open(path))["groups"]
        self.assertLess(groups["profile 90 deg"]["accuracy"], groups["45 deg"]["accuracy"])


if __name__ == "__main__":
    unittest.main()
