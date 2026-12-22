# Tests for upgrade Step F: big-classroom robustness (tools/models/robustness_test.py)
#  - the simulation: a small face is made smaller and enlarged again (48 x 48), light changes the brightness
#  - the saved results: every size x light, the "smallest working face" follows the 5-point rule
#  - the capture never keeps faces smaller than the smallest working size
# Run from the project folder:  python -m unittest tests.test_robustness -v

import json
import os
import unittest

import numpy as np

import config
from tools.models import robustness_test


class TestSimulation(unittest.TestCase):
    def setUp(self):
        self.face = np.random.default_rng(0).integers(0, 256, (48, 48), dtype=np.uint8)

    def test_full_size_normal_light_is_unchanged(self):
        self.assertTrue(np.array_equal(robustness_test.change(self.face, 48, 1.0), self.face))

    def test_small_face_loses_detail_but_keeps_48_by_48(self):
        small = robustness_test.change(self.face, 20, 1.0)
        self.assertEqual(small.shape, (48, 48))
        self.assertLess(small.std(), self.face.std())               # fewer details = less contrast between pixels

    def test_light(self):
        self.assertAlmostEqual(robustness_test.change(self.face, 48, 0.5).mean(), self.face.mean() * 0.5, delta=1)
        self.assertLessEqual(robustness_test.change(self.face, 48, 1.6).max(), 255)


@unittest.skipUnless(os.path.exists(os.path.join(config.BASE_DIR, "results", "robustness.json")),
                     "results/robustness.json (an internal measurement file) is not in the public repository")
class TestResults(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(config.BASE_DIR, "results", "robustness.json")) as f:
            self.report = json.load(f)

    def test_every_size_and_light(self):
        pairs = {(r["size"], r["light"]) for r in self.report["results"]}
        self.assertEqual(pairs, {(s, l) for s in robustness_test.SIZES for l in robustness_test.LIGHTS})
        self.assertEqual(self.report["test_faces"], 7178)

    def test_smallest_working_size_follows_the_rule(self):
        normal = {r["size"]: r["macro_f1"] for r in self.report["results"] if r["light"] == 1.0}
        limit = normal[48] - self.report["works_within_points"]
        smallest = self.report["smallest_working_size"]
        self.assertGreaterEqual(normal[smallest], limit)
        self.assertTrue(all(normal[s] < limit for s in normal if s < smallest))

    def test_capture_never_keeps_faces_too_small_for_my_cnn(self):
        self.assertGreaterEqual(config.CAPTURE_MIN_FACE_PX, self.report["smallest_working_size"])


if __name__ == "__main__":
    unittest.main()
