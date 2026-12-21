# Tests for the RAF-DB last test: v5 as an optional THIRD model (config.V5_MIX_WEIGHT)
#  - default 0.0 = off: v5 is not even loaded, the mix is v3 + v4b exactly as before
#  - on: v3 keeps its head-turn weight, v5 gets V5_MIX_WEIGHT, v4b the rest
# Run from the project folder:  python -m unittest tests.test_v5_mix -v

import unittest
from unittest import mock

import numpy as np

import config
from models import classifier as classifier_module
from core.engagement import EMOTIONS
from tests.test_ensemble_pose import FakeModel


def classifier(with_v5):
    clf = classifier_module.EmotionClassifier.__new__(classifier_module.EmotionClassifier)
    clf.labels, clf.mode = EMOTIONS, "ensemble_pose"
    clf._run_model, clf._run_v4, clf._run_far = FakeModel("happy"), FakeModel("sad"), None
    clf._run_v5 = FakeModel("fear") if with_v5 else None
    return clf


class TestV5Mix(unittest.TestCase):
    def test_off_by_default(self):
        self.assertEqual(config.V5_MIX_WEIGHT, 0.0)

    def test_v5_loaded_only_when_switched_on(self):
        loaded = lambda path: path                                   # no real model: just remember the path
        for weight, expected in ((0.0, None), (0.2, config.V5_MODEL_PATH)):
            with mock.patch.object(classifier_module, "runner", side_effect=loaded), \
                    mock.patch.multiple(config, MODEL_MODE="ensemble_pose", V5_MIX_WEIGHT=weight), \
                    mock.patch.object(classifier_module.os.path, "exists", return_value=True):
                self.assertEqual(classifier_module.EmotionClassifier()._run_v5, expected, weight)

    def test_mix_with_and_without_v5(self):
        frame, boxes = np.zeros((200, 300, 3), np.uint8), [(10, 10, 60, 60), (150, 10, 60, 60)]
        happy, sad, fear = (EMOTIONS.index(e) for e in ("happy", "sad", "fear"))
        with mock.patch.multiple(config, ENSEMBLE_TUNED_WEIGHTS=False, CLASS_BIAS_CALIBRATION=False, ENSEMBLE_FRONTAL_YAW=20,ENSEMBLE_FRONTAL_WEIGHT_V3=0.3,
                                 ENSEMBLE_SIDE_WEIGHT_V3=0.1, TEMPERATURE_SCALING=False, V5_MIX_WEIGHT=0.2):
            before = classifier(with_v5=False).predict(frame, boxes, yaws=[5, 30])
            after = classifier(with_v5=True).predict(frame, boxes, yaws=[5, 30])
        np.testing.assert_allclose(before[0][[happy, sad, fear]], [0.3, 0.7, 0.0], atol=1e-6)   # as before
        np.testing.assert_allclose(after[0][[happy, sad, fear]], [0.3, 0.5, 0.2], atol=1e-6)    # straight
        np.testing.assert_allclose(after[1][[happy, sad, fear]], [0.1, 0.7, 0.2], atol=1e-6)    # turned
        np.testing.assert_allclose(after.sum(axis=1), 1.0, atol=1e-6)


if __name__ == "__main__":
    unittest.main()
