# Tests for the final upgrade Part 1: camera resolution setting, faces cut from the full picture, tiled detection
# Run from the project folder:  python -m unittest tests.test_tiled_detection -v

import json
import os
import unittest
from unittest import mock

import numpy as np

import config
from models import detector as detector_module
from models.classifier import EmotionClassifier


class TestSettings(unittest.TestCase):
    def test_resolution_setting(self):
        self.assertEqual(config.CAMERA_RESOLUTION, (1280, 720))
        self.assertEqual((config.FRAME_WIDTH, config.FRAME_HEIGHT), config.CAMERA_RESOLUTION)
        # camera upgrade 1: tiles ON, but only every few seconds and the top half (results/tile_timing.json: >= 6 FPS)
        self.assertTrue(config.TILED_DETECTION)
        self.assertGreater(config.TILE_EVERY_N_SECONDS, 0)


class TestMerge(unittest.TestCase):
    def test_overlap(self):
        self.assertEqual(detector_module.overlap((0, 0, 10, 10), (0, 0, 10, 10)), 1.0)
        self.assertEqual(detector_module.overlap((0, 0, 10, 10), (20, 20, 10, 10)), 0.0)

    def test_a_face_found_twice_is_kept_once_with_the_better_score(self):
        found = [((100, 100, 30, 30, 0.7), "whole"), ((102, 101, 29, 30, 0.9), "tile"), ((400, 100, 30, 30, 0.8), "other")]
        kept = detector_module.merge(found)
        self.assertEqual([points for _, points in kept], ["tile", "other"])


class TestTiles(unittest.TestCase):
    def test_tiles_map_back_to_full_picture_coordinates(self):
        detector = detector_module.FaceDetector.__new__(detector_module.FaceDetector)
        calls = []

        def fake_yunet(part):
            calls.append(part.shape[:2])
            return [((20, 40, 60, 60, 0.9), [(30.0, 50.0)] * 5)]       # one face in every (enlarged) part

        detector._detect_yunet = fake_yunet
        frame = np.zeros((720, 1280, 3), np.uint8)
        with mock.patch.multiple(config, TILE_OVERLAP=0.2, TILE_UPSCALE=2.0, TILE_TOP_ONLY=False):
            found = detector._detect_tiles(frame)
        self.assertEqual(len(calls), 4)                                # 2 x 2 parts
        calls.clear()
        with mock.patch.multiple(config, TILE_OVERLAP=0.2, TILE_UPSCALE=2.0, TILE_TOP_ONLY=True):
            detector._detect_tiles(frame)
        self.assertEqual(len(calls), 2)                                # camera upgrade 1: the top half only
        self.assertEqual(calls[0], (864, 1536))                        # (360 x 1.2) x 2, (640 x 1.2) x 2
        tile_w = int(1280 / 2 * 1.2)
        self.assertEqual(found[0][0][:4], (10, 20, 30, 30))            # top-left part: only divided by 2
        self.assertEqual(found[1][0][:2], (10 + 1280 - tile_w, 20))    # top-right part: moved to the right
        self.assertEqual(found[1][1][0], (15.0 + 1280 - tile_w, 25.0))


class TestFullResolutionCrop(unittest.TestCase):
    def test_face_cut_from_the_full_picture(self):
        # A 40 x 40 face in a 1920 x 1080 picture is cut at its own size and only then made 48 x 48
        frame = np.zeros((1080, 1920), np.uint8)
        frame[500:540, 1500:1540] = 200
        face = EmotionClassifier.preprocess(None, frame, (1500, 500, 40, 40))
        self.assertEqual(face.shape, (48, 48))
        self.assertGreater(face.mean(), 0.7)                           # it is the bright face, not a resized frame


@unittest.skipUnless(os.path.exists(os.path.join(config.BASE_DIR, "results", "tiled_detection.json")),
                     "results/tiled_detection.json (an internal measurement file) is not in the public repository")
class TestResults(unittest.TestCase):
    def test_tile_results_saved(self):
        with open(os.path.join(config.BASE_DIR, "results", "tiled_detection.json")) as f:
            report = json.load(f)
        self.assertEqual([r["size"] for r in report["rows"]], [20, 24, 28, 32, 36, 48])
        for row in report["rows"]:
            self.assertGreaterEqual(row["tiles"]["found_pct"], row["whole"]["found_pct"])


if __name__ == "__main__":
    unittest.main()
