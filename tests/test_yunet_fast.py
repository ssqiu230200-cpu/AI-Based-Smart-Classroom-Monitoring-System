# v1.4.0 speed: YuNet run by ONNX Runtime (models/yunet_fast.py) must give the SAME faces as OpenCV, from the same,
# unchanged model file; without the package OpenCV is used as before.
# Run from the project folder:  python -m unittest tests.test_yunet_fast -v

import glob
import hashlib
import os
import sys
import unittest
from unittest import mock

import cv2
import numpy as np

import config
from models import detector
from models.yunet_fast import FastYuNet

HAS_FACES = len(glob.glob(os.path.join(config.BASE_DIR, "dataset", "FER2013", "test", "*", "*.jpg"))) > 100
TOOLS = os.path.join(config.BASE_DIR, "tools", "camera")


def ordered(faces):
    faces = np.zeros((0, 15)) if faces is None else np.asarray(faces)
    return faces[np.lexsort((faces[:, 1], faces[:, 0]))]


class TestSameResults(unittest.TestCase):
    def setUp(self):
        with open(config.YUNET_PATH, "rb") as f:
            self.before = hashlib.sha256(f.read()).hexdigest()
        self.opencv = cv2.FaceDetectorYN_create(config.YUNET_PATH, "", (320, 320),
                                                score_threshold=config.YUNET_SCORE_THRESHOLD)
        self.fast = FastYuNet()

    def tearDown(self):
        with open(config.YUNET_PATH, "rb") as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest(), self.before)       # the model file is only read

    @unittest.skipUnless(HAS_FACES and os.path.isdir(TOOLS), "needs dataset/FER2013/test")
    def test_same_faces_boxes_points_and_scores(self):
        if TOOLS not in sys.path:
            sys.path.append(TOOLS)
        from tools.camera import synthetic_classroom as sim
        room = sim.graded_classroom(seed=4)[0]
        pictures = [room, (room * 0.4).astype(np.uint8), cv2.resize(room[:432, :768], None, fx=2, fy=2), room[:500, :701]]
        total = 0
        for picture in pictures:
            self.opencv.setInputSize((picture.shape[1], picture.shape[0]))
            expected, got = ordered(self.opencv.detect(picture)[1]), ordered(self.fast.detect(picture)[1])
            self.assertEqual(len(expected), len(got), picture.shape)
            total += len(got)
            if len(got):
                self.assertLess(np.abs(expected - got).max(), 0.05)
        self.assertGreater(total, 10)

    def test_picture_without_a_face(self):
        self.assertIsNone(self.fast.detect(np.full((720, 1280, 3), 90, np.uint8))[1])


class TestSwitch(unittest.TestCase):
    def test_config_chooses_the_program(self):
        with mock.patch.object(config, "YUNET_BACKEND", "onnxruntime"):
            self.assertIsInstance(detector.make_yunet(), FastYuNet)
        with mock.patch.object(config, "YUNET_BACKEND", "opencv"):
            self.assertNotIsInstance(detector.make_yunet(), FastYuNet)

    def test_missing_package_uses_opencv(self):
        with mock.patch.object(config, "YUNET_BACKEND", "onnxruntime"), mock.patch.dict(sys.modules, {"onnxruntime": None}):
            self.assertNotIsInstance(detector.make_yunet(), FastYuNet)


if __name__ == "__main__":
    unittest.main()
