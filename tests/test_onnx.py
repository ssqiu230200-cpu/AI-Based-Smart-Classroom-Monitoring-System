# Tests for the final upgrade Part 5: faster with ONNX Runtime
#  - INFERENCE_BACKEND = "onnx" runs the SAME network with the SAME weights (answers almost identical to Keras)
#  - a missing ONNX file falls back to Keras; "keras" = exactly as before
#  - all faces of a frame go to the CNN in one batch; CNN_EVERY_N_FRAMES is the older PREDICT_EVERY_N_FRAMES
# Run from the project folder:  python -m unittest tests.test_onnx -v

import os
import unittest
from unittest import mock

import numpy as np

import config
from models.classifier import EmotionClassifier, OnnxModel, runner

V3 = os.path.join(config.MODELS_DIR, config.MODEL_FILES["v3"])
HAVE_ONNX = all(os.path.exists(os.path.join(config.MODELS_DIR, config.ONNX_FILES[n])) for n in ("v3", "v4b"))


@unittest.skipUnless(HAVE_ONNX, "run tools\\models\\export_onnx.py first")
class TestBackend(unittest.TestCase):
    def test_onnx_runner_and_same_answers(self):
        batch = np.random.default_rng(0).random((25, 48, 48, 1)).astype(np.float32)   # 25 faces, one batch
        with mock.patch.object(config, "INFERENCE_BACKEND", "onnx"):
            fast = runner(V3)
        with mock.patch.object(config, "INFERENCE_BACKEND", "keras"):
            normal = runner(V3)
        self.assertIsInstance(fast, OnnxModel)
        a, b = fast(batch).numpy(), normal(batch).numpy()
        self.assertEqual(a.shape, (25, 7))
        self.assertLess(float(np.abs(a - b).max()), 1e-3)
        self.assertTrue(np.array_equal(a.argmax(1), b.argmax(1)))

    def test_mirror_averaging_works_with_onnx(self):
        batch = np.random.default_rng(1).random((3, 48, 48, 1)).astype(np.float32)
        with mock.patch.object(config, "INFERENCE_BACKEND", "onnx"):
            result = EmotionClassifier.run(runner(V3), batch, True)
        self.assertEqual(result.shape, (3, 7))
        self.assertTrue(np.allclose(result.sum(axis=1), 1.0, atol=1e-4))

    def test_whole_classifier_on_onnx(self):
        with mock.patch.object(config, "INFERENCE_BACKEND", "onnx"):
            clf = EmotionClassifier()
        self.assertIsInstance(clf._run_model, OnnxModel)
        # the partner (v6arch since 2026-11-20) has no ONNX file -> it correctly uses Keras (see TestFallback)
        partner_onnx = os.path.join(config.MODELS_DIR, config.ONNX_FILES[config.V4_MODEL])
        self.assertEqual(isinstance(clf._run_v4, OnnxModel), os.path.exists(partner_onnx))
        frame = np.random.default_rng(2).integers(0, 255, (200, 300, 3)).astype(np.uint8)
        result = clf.predict(frame, [(10, 10, 60, 60), (150, 20, 50, 50)], yaws=[0, 30])
        self.assertEqual(result.shape, (2, 7))


@unittest.skipUnless(os.path.exists(config.MODEL_PATH), "trained model files are not in the public repository (see README)")
class TestFallback(unittest.TestCase):
    def test_missing_onnx_file_uses_keras(self):
        with mock.patch.object(config, "INFERENCE_BACKEND", "onnx"), \
                mock.patch.dict(config.ONNX_FILES, {"v3": "no_such_model.onnx"}):
            model = runner(V3)
        self.assertNotIsInstance(model, OnnxModel)

    def test_keras_is_as_before(self):
        with mock.patch.object(config, "INFERENCE_BACKEND", "keras"):
            self.assertNotIsInstance(runner(V3), OnnxModel)


class TestSettings(unittest.TestCase):
    def test_settings(self):
        self.assertIn(config.INFERENCE_BACKEND, ("keras", "onnx"))
        self.assertEqual(config.PREDICT_EVERY_N_FRAMES, config.CNN_EVERY_N_FRAMES)
        self.assertTrue(config.ENSEMBLE_MIRROR_AVERAGING)                    # mirror averaging stays on
        self.assertEqual(config.ONNX_FILES["v4b"], "emotion_model_v4b.onnx")

    @unittest.skipUnless(os.path.exists(os.path.join(config.BASE_DIR, ".gitignore")), "no .gitignore here (portable edition)")
    def test_onnx_files_never_in_backups_or_git(self):
        with open(os.path.join(config.BASE_DIR, ".gitignore"), encoding="utf-8") as f:
            self.assertIn("emotion_model_*.onnx", f.read())


if __name__ == "__main__":
    unittest.main()
