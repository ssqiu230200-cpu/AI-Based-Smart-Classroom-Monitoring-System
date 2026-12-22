# Tests for upgrade Step E: Grad-CAM of my CNN (tools/models/gradcam.py)
#  - the Grad-CAM model gives the last convolution layer and the same answer as my CNN
#  - heatmaps are 48 x 48, between 0 and 1; the band shares are right
#  - the results exist and use only the public FER2013 test set
# Run from the project folder:  python -m unittest tests.test_gradcam -v

import json
import os
import unittest

import numpy as np

import config
from tools.models import gradcam


# Trained models and the Grad-CAM pictures (dataset faces) are not in the public repository: skip without them
MODEL_PRESENT = os.path.exists(config.MODEL_PATH)
GRADCAM_PRESENT = os.path.exists(os.path.join(config.BASE_DIR, "results", "gradcam", "gradcam.json"))


@unittest.skipUnless(MODEL_PRESENT, "trained model files are not in the public repository (see README)")
class TestGradCam(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tensorflow.keras.models import load_model
        cls.model = load_model(config.MODEL_PATH, compile=False)
        cls.cam_model = gradcam.gradcam_model(cls.model)

    def test_same_answer_as_my_cnn(self):
        faces = np.random.default_rng(0).random((3, 48, 48, 1)).astype("float32")
        conv, predictions = self.cam_model(faces, training=False)
        self.assertEqual(tuple(conv.shape), (3, 6, 6, 256))
        np.testing.assert_allclose(predictions.numpy(), self.model(faces, training=False).numpy(), atol=1e-5)

    def test_heatmaps_48_by_48_between_0_and_1(self):
        faces = np.random.default_rng(1).random((2, 48, 48)).astype("float32")
        heats = gradcam.heatmaps(self.cam_model, faces, np.array([3, 5]))
        self.assertEqual(heats.shape, (2, 48, 48))
        self.assertGreaterEqual(heats.min(), 0.0)
        self.assertLessEqual(heats.max(), 1.0 + 1e-6)

    def test_band_share(self):
        heat = np.zeros((48, 48))
        heat[30:44] = 1.0                                   # all heat on the mouth band
        self.assertEqual(gradcam.band_share(heat, gradcam.MOUTH_ROWS), 1.0)
        self.assertEqual(gradcam.band_share(heat, gradcam.EYE_ROWS), 0.0)
        self.assertEqual(gradcam.band_share(np.ones((48, 48)), gradcam.EYE_ROWS), 14 / 48)   # even spread: 29%


@unittest.skipUnless(GRADCAM_PRESENT, "Grad-CAM results (dataset pictures) are not in the public repository")
class TestResults(unittest.TestCase):
    def test_results_from_the_public_test_set_only(self):
        folder = os.path.join(config.BASE_DIR, "results", "gradcam")
        with open(os.path.join(folder, "gradcam.json")) as f:
            report = json.load(f)
        self.assertEqual(report["data"], "FER2013 public test set")
        self.assertTrue(os.path.exists(os.path.join(folder, "gradcam_grid.png")))
        for emotion, numbers in report["emotions"].items():
            self.assertEqual(len(numbers["examples"]), 2, emotion)
            for example in numbers["examples"]:
                self.assertTrue(os.path.exists(os.path.join(folder, example["file"])))
                self.assertTrue(os.path.exists(os.path.join(config.BASE_DIR, "dataset", "FER2013", "test", emotion,
                                                            example["test_image"])))


if __name__ == "__main__":
    unittest.main()
