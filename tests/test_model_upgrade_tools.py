# Model upgrade tools: candidate mixing, the validation guard in tuning, and the acting test saving COUNTS only.
# Run from the project folder:  python -m unittest tests.test_model_upgrade_tools -v

import json
import os
import tempfile
import unittest
from collections import Counter
from unittest import mock

import numpy as np

from tools.camera import acting_test
from tools.models import final_candidates as F

LABELS = acting_test.LABELS


class TestMix(unittest.TestCase):
    def setUp(self):
        self.p = {"v3": np.array([[1.0, 0, 0, 0, 0, 0, 0]] * 2), "v4c": np.array([[0, 1.0, 0, 0, 0, 0, 0]] * 2)}

    def test_weights_by_head_turn(self):
        c = F.candidate("x", ("v3", "v4c"), (0.8, 0.2))
        out = F.mix(self.p, c, np.array([True, False]))
        np.testing.assert_allclose(out[0, :2], [0.8, 0.2])
        np.testing.assert_allclose(out[1, :2], [0.2, 0.8])

    def test_one_model_and_bias(self):
        p = {"v4c": np.array([[0.4, 0.3, 0.3, 0, 0, 0, 0]])}
        c = F.candidate("x", ("v4c",), bias=[0, 1.0, 0, 0, 0, 0, 0])
        out = F.mix(p, c, np.array([True]))
        self.assertAlmostEqual(float(out.sum()), 1.0, places=6)
        self.assertEqual(int(out.argmax()), 1)


class TestTuneGuard(unittest.TestCase):
    def test_floor_not_reached_is_reported(self):
        with mock.patch.object(F, "fer_val_accuracy", return_value=50.0), mock.patch.object(F, "goal", return_value=1.0):
            c = F.tune({}, ("v3", "v4c"), floor=79.0)
        self.assertFalse(c["reached_floor"])
        self.assertEqual(c["max_fer_val_accuracy"], 50.0)

    def test_floor_reached_by_weights(self):
        with mock.patch.object(F, "fer_val_accuracy", return_value=80.0), mock.patch.object(F, "goal", return_value=1.0):
            c = F.tune({}, ("v3", "v4c"), floor=79.0)
        self.assertTrue(c["reached_floor"])


class TestActingTestSavesCountsOnly(unittest.TestCase):
    def test_only_json_and_md_with_numbers(self):
        cands = [{"name": "A"}, {"name": "B"}]
        counts = {n: {e: Counter() for e in LABELS} for n in ("A", "B")}
        counts["A"]["fear"].update({"fear": 8, "sad": 2})
        counts["B"]["fear"].update({"neutral": 10})
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(acting_test, "OUT", folder), \
                mock.patch("builtins.print"):
            acting_test.save(cands, counts, Counter({"fear": 10}), stopped=True)
            self.assertEqual(sorted(os.listdir(folder)), ["acting_test.json", "acting_test.md"])
            with open(os.path.join(folder, "acting_test.json")) as f:
                data = json.load(f)
        self.assertEqual(data["correct_percent"]["A"]["fear"], 80.0)
        self.assertEqual(data["correct_percent"]["B"]["fear"], 0.0)
        self.assertIsNone(data["correct_percent"]["A"]["happy"])
        self.assertEqual(data["acted"], ["fear"])

    def test_remake_keeps_only_the_acted_emotions(self):
        cands = [{"name": "A"}]
        counts = {"A": {e: Counter() for e in LABELS}}
        counts["A"]["fear"].update({"fear": 5, "sad": 5})
        counts["A"]["happy"].update({"neutral": 10})                     # "happy" was NOT acted on purpose
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(acting_test, "OUT", folder), \
                mock.patch("builtins.print"):
            acting_test.save(cands, counts, Counter({"fear": 10, "happy": 10}), stopped=False)
            acting_test.remake(["fear"])
            with open(os.path.join(folder, "acting_test.json")) as f:
                data = json.load(f)
            with open(os.path.join(folder, "acting_test.md"), encoding="utf-8") as f:
                text = f.read()
            self.assertEqual(sorted(os.listdir(folder)), ["acting_test.json", "acting_test.md"])
        self.assertEqual(data["acted"], ["fear"])
        self.assertEqual(data["correct_percent"]["A"]["mean of acted emotions"], 50.0)
        self.assertNotIn("| happy |", text)


class TestActingLightCheck(unittest.TestCase):
    def test_brightness_and_size_of_the_face_box(self):
        gray = np.zeros((100, 100), np.uint8)
        gray[10:50, 20:80] = 100
        self.assertEqual(acting_test.face_light(gray, (20, 10, 60, 40)), (100.0, 40))

    def test_warnings(self):
        self.assertIn("TOO DARK", acting_test.light_warning(acting_test.TOO_DARK - 1, 200))
        self.assertIn("TOO FAR", acting_test.light_warning(150, acting_test.TOO_FAR - 1))
        self.assertIsNone(acting_test.light_warning(150, 200))

    def test_summary_is_numbers_only(self):
        s = acting_test.light_summary({"fear": {"brightness": [30, 90], "size": [100, 20]},
                                       "happy": {"brightness": [], "size": []}})
        self.assertEqual(s["fear"]["too_dark_percent"], 50.0)
        self.assertEqual(s["fear"]["too_far_percent"], 50.0)
        self.assertNotIn("happy", s)
        for value in s["fear"].values():
            self.assertIsInstance(value, float)


if __name__ == "__main__":
    unittest.main()
