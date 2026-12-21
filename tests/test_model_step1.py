# Model upgrade Step 1: tuned mix weights + per-emotion bias. Both switches OFF = exactly as before.
# Run from the project folder:  python -m unittest tests.test_model_step1 -v

import unittest
from unittest import mock

import numpy as np

import config
from models.classifier import class_bias, v3_weight

LABELS = ["angry", "disgust", "fear", "happy", "neutral", "sad", "surprise"]


class TestSwitchesFollowTheLiveSet(unittest.TestCase):
    def test_on_only_with_the_new_mix(self):
        # 2026-11-20: the student chose v3 + v6arch tuned - both switches follow config.LIVE_MODEL_SET
        new = config.LIVE_MODEL_SET in ("v3+v6b_tuned", "v3+v6arch_tuned")      # 2026-11-22: v6b tuned is live
        self.assertEqual(config.ENSEMBLE_TUNED_WEIGHTS, new)
        self.assertEqual(config.CLASS_BIAS_CALIBRATION, new)

    @mock.patch.multiple(config, ENSEMBLE_TUNED_WEIGHTS=False, CLASS_BIAS_CALIBRATION=False)
    def test_off_means_unchanged(self):
        p = np.array([[0.1, 0.05, 0.05, 0.2, 0.4, 0.15, 0.05]])
        self.assertIs(class_bias(p, LABELS), p)
        self.assertEqual(v3_weight(None), config.ENSEMBLE_FRONTAL_WEIGHT_V3)
        self.assertEqual(v3_weight(40), config.ENSEMBLE_SIDE_WEIGHT_V3)


class TestTunedWeights(unittest.TestCase):
    @mock.patch.object(config, "ENSEMBLE_TUNED_WEIGHTS", True)
    def test_tuned_weights_used(self):
        self.assertEqual(v3_weight(5), config.TUNED_FRONTAL_WEIGHT_V3)
        self.assertEqual(v3_weight(-40), config.TUNED_SIDE_WEIGHT_V3)


class TestClassBias(unittest.TestCase):
    @mock.patch.object(config, "CLASS_BIAS_CALIBRATION", True)
    def test_bias_moves_rare_emotion_up_and_sums_to_one(self):
        p = np.array([[0.05, 0.30, 0.05, 0.05, 0.40, 0.10, 0.05]])
        with mock.patch.object(config, "CLASS_BIAS", {"disgust": 1.0}):
            out = class_bias(p, LABELS)
        self.assertAlmostEqual(float(out.sum()), 1.0, places=6)
        self.assertEqual(LABELS[int(out.argmax())], "disgust")      # 0.30 x e = 0.82 > 0.40
        self.assertEqual(LABELS[int(p.argmax())], "neutral")         # input unchanged

    @mock.patch.object(config, "CLASS_BIAS_CALIBRATION", True)
    def test_zero_bias_changes_nothing(self):
        p = np.random.default_rng(0).dirichlet(np.ones(7), 5)
        with mock.patch.object(config, "CLASS_BIAS", {e: 0.0 for e in LABELS}):
            np.testing.assert_allclose(class_bias(p, LABELS), p, atol=1e-9)

    @mock.patch.object(config, "CLASS_BIAS_CALIBRATION", True)
    def test_no_faces(self):
        self.assertEqual(len(class_bias(np.empty((0, 7)), LABELS)), 0)


if __name__ == "__main__":
    unittest.main()
