# Tests for upgrade Step G: v3 and v4 work TOGETHER (MODEL_MODE = "ensemble_pose"), v3 is never replaced
#  - frontal faces: frontal weights; side faces: side weights (mostly v4); beyond the limit: no emotion
#  - without the v4 file the system falls back to v3 (never crashes); "v3" mode = exactly as before
#  - the head-turn warp used for training and for the side-face test
# Run from the project folder:  python -m unittest tests.test_ensemble_pose -v

import os
import unittest
from unittest import mock

import numpy as np

import config
from models import classifier as classifier_module
from core import head_pose
from core.engagement import EMOTIONS, student_state, update_student
from core.tracker import Track
from tests.test_multi_cue import project
from tools.models.pose_warp import augment, yaw_warp


class TestWeights(unittest.TestCase):
    def test_weights_by_head_turn(self):
        with mock.patch.multiple(config, ENSEMBLE_TUNED_WEIGHTS=False, CLASS_BIAS_CALIBRATION=False, ENSEMBLE_FRONTAL_YAW=20,ENSEMBLE_FRONTAL_WEIGHT_V3=0.6,
                                 ENSEMBLE_SIDE_WEIGHT_V3=0.2):
            self.assertEqual(classifier_module.v3_weight(None), 0.6)       # not measured = frontal
            self.assertEqual(classifier_module.v3_weight(10), 0.6)
            self.assertEqual(classifier_module.v3_weight(-19.9), 0.6)
            self.assertEqual(classifier_module.v3_weight(25), 0.2)         # side face: mostly v4
            self.assertEqual(classifier_module.v3_weight(-40), 0.2)


class FakeModel:
    """Stands for a CNN: always the same answer (one emotion), so the mixing can be checked."""

    def __init__(self, emotion):
        self.row = np.eye(len(EMOTIONS))[EMOTIONS.index(emotion)].astype(np.float32)

    def __call__(self, batch):
        return mock.Mock(numpy=lambda: np.tile(self.row, (len(batch), 1)))


# Trained models are not in the public repository (dataset licences): tests that load them skip without them
MODELS_PRESENT = os.path.exists(os.path.join(config.MODELS_DIR, config.MODEL_FILES["v3"]))
NO_MODELS = "trained model files are not in the public repository (see README)"


@unittest.skipUnless(MODELS_PRESENT, NO_MODELS)
class TestMixing(unittest.TestCase):
    def classifier(self, with_v4=True):
        clf = classifier_module.EmotionClassifier.__new__(classifier_module.EmotionClassifier)
        clf.labels, clf.mode = EMOTIONS, "ensemble_pose" if with_v4 else "v3"
        clf._run_model, clf._run_v4 = FakeModel("happy"), FakeModel("sad") if with_v4 else None
        clf._run_far = None                                        # far faces as near faces (FAR_FACE_MODEL off)
        return clf

    def test_frontal_and_side_faces_mixed_differently(self):
        frame = np.zeros((200, 300, 3), np.uint8)
        boxes = [(10, 10, 60, 60), (150, 10, 60, 60)]
        with mock.patch.multiple(config, ENSEMBLE_TUNED_WEIGHTS=False, CLASS_BIAS_CALIBRATION=False, ENSEMBLE_FRONTAL_YAW=20,ENSEMBLE_FRONTAL_WEIGHT_V3=0.6,
                                 ENSEMBLE_SIDE_WEIGHT_V3=0.2):
            result = self.classifier().predict(frame, boxes, yaws=[5, 30])
        happy, sad = EMOTIONS.index("happy"), EMOTIONS.index("sad")
        self.assertAlmostEqual(result[0][happy], 0.6)                       # frontal: 0.6 v3 + 0.4 v4
        self.assertAlmostEqual(result[1][sad], 0.8)                         # side: 0.2 v3 + 0.8 v4

    def test_v3_mode_is_v3_alone(self):
        result = self.classifier(with_v4=False).predict(np.zeros((100, 100, 3), np.uint8), [(0, 0, 50, 50)], yaws=[30])
        self.assertEqual(EMOTIONS[int(result[0].argmax())], "happy")

    def test_missing_v4_file_falls_back_to_v3(self):
        missing = os.path.join(config.MODELS_DIR, "no_such_model.keras")
        with mock.patch.multiple(config, V4_MODEL_PATH=missing, V4_FALLBACK_PATH=missing):
            clf = classifier_module.EmotionClassifier(mode="ensemble_pose")
        self.assertEqual((clf.mode, clf._run_v4), ("v3", None))

    def test_missing_v4b_file_falls_back_to_v4(self):
        with mock.patch.object(config, "V4_MODEL_PATH", os.path.join(config.MODELS_DIR, "no_such_model.keras")):
            clf = classifier_module.EmotionClassifier(mode="ensemble_pose")
        self.assertEqual((clf.mode, clf.partner), ("ensemble_pose", config.MODEL_FILES["v4"]))

    def test_live_partner_of_v3(self):
        # 2026-11-22: v6b is the partner (LIVE_MODEL_SET "v3+v6b_tuned"); v6arch / v4b = fallbacks
        expected = {"v3+v6b_tuned": "v6b", "v3+v6arch_tuned": "v6arch"}.get(config.LIVE_MODEL_SET, "v4b")
        self.assertEqual(config.V4_MODEL, expected)
        clf = classifier_module.EmotionClassifier(mode="ensemble_pose")
        self.assertEqual((clf.mode, clf.partner, clf.partner_key), ("ensemble_pose", config.MODEL_FILES[expected], expected))


class TestBeyondTheLimit(unittest.TestCase):
    def test_no_emotion_beyond_the_side_limit_in_ensemble_pose(self):
        with mock.patch.multiple(config, MODEL_MODE="ensemble_pose", SIDE_FACE_SKIP=False, SIDE_FACE_YAW=30,
                                 HEAD_POSE=False, ENGAGEMENT_MODEL="emotion_only"):
            self.assertTrue(head_pose.enabled())
            self.assertTrue(head_pose.skips_side_faces())
            track = Track(1, (0, 0, 100, 100))
            for _ in range(5):
                head_pose.observe(track, project(50, 0))
                update_student(track, None if track.side_now else np.eye(len(EMOTIONS))[0])
            state = student_state(track)
            self.assertIsNone(state["emotion"])                             # only the head direction
            self.assertEqual(state["head"], "side")
            self.assertGreater(abs(track.yaw_now), 30)

    def test_v3_mode_changes_nothing(self):
        with mock.patch.multiple(config, MODEL_MODE="v3", SIDE_FACE_SKIP=False, HEAD_POSE=False,
                                 ENGAGEMENT_MODEL="emotion_only"):
            self.assertFalse(head_pose.enabled())
            self.assertFalse(head_pose.skips_side_faces())


class TestHeadTurnWarp(unittest.TestCase):
    def setUp(self):
        self.face = np.random.default_rng(0).integers(0, 256, (48, 48)).astype(np.uint8)

    def test_straight_face_unchanged_turned_face_different(self):
        self.assertTrue(np.array_equal(yaw_warp(self.face, 0), self.face))
        for angle in (15, 30, 45):
            turned = yaw_warp(self.face, angle)
            self.assertEqual(turned.shape, (48, 48))
            self.assertFalse(np.array_equal(turned, self.face))
        self.assertFalse(np.array_equal(yaw_warp(self.face, 30), yaw_warp(self.face, -30)))   # both directions

    def test_training_augmentation_keeps_a_valid_face(self):
        out = augment(self.face, np.random.default_rng(1))
        self.assertEqual(out.shape, (48, 48))
        self.assertGreaterEqual(out.min(), 0)
        self.assertLessEqual(out.max(), 255)


class TestFiles(unittest.TestCase):
    @unittest.skipUnless(MODELS_PRESENT, NO_MODELS)
    def test_v3_is_never_replaced(self):
        self.assertTrue(os.path.exists(os.path.join(config.MODELS_DIR, config.MODEL_FILES["v3"])))
        self.assertNotEqual(config.MODEL_FILES["v3"], config.MODEL_FILES["v4"])
        for name in ("v4", "v4b"):                                          # v4 stays as the fallback
            self.assertTrue(os.path.exists(os.path.join(config.MODELS_DIR, config.MODEL_FILES[name])))

    @unittest.skipUnless(os.path.exists(os.path.join(config.BASE_DIR, ".gitignore")), "no .gitignore here (portable edition)")
    def test_token_and_csv_never_in_the_project(self):
        self.assertFalse(os.path.exists(os.path.join(config.BASE_DIR, "kaggle.json")))
        self.assertFalse(os.path.exists(os.path.join(config.BASE_DIR, ".kaggle")))
        with open(os.path.join(config.BASE_DIR, ".gitignore"), encoding="utf-8") as f:
            ignored = f.read()
        for name in ("kaggle.json", "fer2013.csv"):
            self.assertIn(name, ignored)


if __name__ == "__main__":
    unittest.main()
