# Tests for the final upgrade Part 3: far faces (20-35 px) in the live system
#  - with FAR_FACE_EMOTION on, a far face gets an emotion (v3 + v4b), is marked "far" and counts HALF in the class %
#  - near faces (36 px and more) count fully; without far faces every number is exactly as before
#  - the count of far faces is in the class numbers, the per-second record, "Why?" and the dashboard texts ("Far")
# Run from the project folder:  python -m unittest tests.test_far_faces -v

import json
import os
import unittest
from unittest import mock

import config
from core import explain
from core.engagement import class_stats, student_state
from core.engine import draw_student, public_student, timeline_record
from tests.test_face_sizes import HEAD_ON, student

FAR_ON = dict(HEAD_ON, FAR_FACE_EMOTION=True, FAR_FACE_WEIGHT=0.5)


def states(sizes, emotion_level=None):
    """Students with these face sizes (each 'sad' = Low engagement by my CNN), IDs S01, S02 ..."""
    result = [student_state(student(size)) for size in sizes]
    for number, state in enumerate(result):
        state["id"] = f"S{number + 1:02d}"
    return result


class TestSettings(unittest.TestCase):
    def test_settings(self):
        self.assertTrue(config.FAR_FACE_EMOTION)
        self.assertEqual(config.FAR_FACE_WEIGHT, 0.5)
        self.assertEqual(config.FAR_FACE_MODEL, "ensemble_pose")       # far faces are read by the same live mix


class TestFarFace(unittest.TestCase):
    def test_far_face_gets_an_emotion_and_the_far_mark(self):
        with mock.patch.multiple(config, **FAR_ON):
            for size in (20, 28, 35):
                state = student_state(student(size))
                self.assertEqual(state["emotion"], "sad", size)
                self.assertTrue(state["far"], size)
                self.assertFalse(state["too_small"])
                self.assertEqual(state["weight"], 0.5)

    def test_near_face_counts_fully(self):
        with mock.patch.multiple(config, **FAR_ON):
            state = student_state(student(36))
            self.assertFalse(state["far"])
            self.assertEqual(state["weight"], 1.0)

    def test_switch_off_is_head_only_as_before(self):
        with mock.patch.multiple(config, **HEAD_ON):
            state = student_state(student(28))
            self.assertIsNone(state["emotion"])
            self.assertTrue(state["too_small"])
            self.assertNotIn("far", state)


class TestHalfWeight(unittest.TestCase):
    def test_far_faces_count_half_in_the_percentages(self):
        with mock.patch.multiple(config, **FAR_ON):
            group = states([48, 48, 24, 24])
            group[0]["level"], group[0]["participating"] = "High", True     # one near student is engaged
            stats = class_stats(group)
            # weights: near 1 + 1, far 0.5 + 0.5 = 3; Low = 1 (near) + 0.5 + 0.5 = 2 of 3
            self.assertEqual((stats["total"], stats["low"], stats["far"]), (4, 3, 2))
            self.assertAlmostEqual(stats["low_share_pct"], 200 / 3)
            self.assertAlmostEqual(stats["engagement_pct"], 100 / 3)
            self.assertAlmostEqual(stats["participating_pct"], 100 / 3)

    def test_only_near_faces_numbers_exactly_as_before(self):
        group = None
        with mock.patch.multiple(config, **FAR_ON):
            group = states([40, 48, 60, 72])
            group[0]["level"] = "High"
            on = class_stats(group)
        with mock.patch.multiple(config, **HEAD_ON):
            off = class_stats([{k: v for k, v in s.items() if k not in ("far", "weight")} for s in group])
        for key in ("engagement_pct", "low_share_pct", "participating_pct", "total", "low"):
            self.assertEqual(on[key], off[key], key)
        self.assertEqual(on["far"], 0)


class TestShown(unittest.TestCase):
    def test_record_why_and_dashboard(self):
        with mock.patch.multiple(config, **FAR_ON):
            group = states([24, 30, 48, 60])
            stats = class_stats(group)
            record = timeline_record(1000.0, stats)
            self.assertEqual(record["far"], 2)
            numbers = explain.reason_numbers([dict(record, time=1000.0 - i) for i in range(10)], 1000.0)
            self.assertEqual(numbers["far_pct"], 50.0)
            self.assertTrue(public_student(group[0])["far"])
            self.assertFalse(public_student(group[2])["far"])

    def test_video_label_says_far(self):
        import numpy as np
        frame = np.zeros((200, 200, 3), np.uint8)
        with mock.patch.multiple(config, **FAR_ON):
            state = student_state(student(24))
        with mock.patch("core.engine.cv2.putText") as put:
            draw_student(frame, dict(state, id="S01"), show_labels=True)
        self.assertEqual(put.call_args[0][1], "S01 Sad (far)")

    def test_far_in_three_languages(self):
        expected = {"en": "Far {n}", "ckb": "دوور {n}", "ms": "Jauh {n}"}
        for lang, text in expected.items():
            with open(os.path.join(config.BASE_DIR, "translations", f"{lang}.json"), encoding="utf-8") as f:
                texts = json.load(f)
            self.assertEqual(texts["live.too_small_n"], text)
            self.assertIn("explain.far_pct", texts)
            self.assertNotIn("small", texts["live.too_small_for_emotion"].lower())


if __name__ == "__main__":
    unittest.main()
