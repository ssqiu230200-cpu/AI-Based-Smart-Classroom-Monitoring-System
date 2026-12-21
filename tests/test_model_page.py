# Tests for the "AI Model" page: own CNN, FER2013 dataset and evaluation results in the dashboard,
# and "Try the model" (real CNN on FER2013 test faces - here with a fake classifier, so no TensorFlow needed)
# Run from the project folder:  python -m unittest discover tests -v

import os
import random
import tempfile
import unittest
from unittest import mock

import cv2
import numpy as np

import app as app_module
import config
from app import app
from core.demo import DemoEngine
from core.engagement import EMOTIONS
from web import model_page
from database import db

FETCH = {"X-Requested-With": "fetch"}


class FakeClassifier:
    """Always answers 'happy' with 90%."""
    def predict(self, frame, boxes):
        self.frame_shape, self.boxes = frame.shape, boxes
        row = np.full(len(EMOTIONS), 0.1 / (len(EMOTIONS) - 1))
        row[EMOTIONS.index("happy")] = 0.9
        return np.array([row for _ in boxes])


class TestPageData(unittest.TestCase):
    def test_numbers_come_from_the_results_files(self):
        data = model_page.page_data()
        if data["report"] is None:
            self.skipTest("results/model_report.json not made yet")
        report = data["report"]
        self.assertEqual(len(report["models"]), 4)
        self.assertEqual(sum(m["live"] for m in report["models"]), 1)
        self.assertEqual([d["emotion"] for d in report["dataset"]], EMOTIONS)
        for row in report["live"]["matrix"]:
            self.assertAlmostEqual(sum(cell["pct"] for cell in row), 100, delta=4)     # % of each true emotion
        self.assertEqual(data["model_file"], os.path.basename(config.MODEL_PATH))

    def test_missing_results_are_handled(self):
        with mock.patch.object(model_page, "load_results", return_value=None):
            data = model_page.page_data()
        self.assertIsNone(data["report"])


class TestTryModel(unittest.TestCase):
    def setUp(self):
        # A tiny fake "dataset/FER2013/test" with 2 faces per emotion (48x48 grey squares)
        self.folder = tempfile.TemporaryDirectory()
        for emotion in EMOTIONS:
            os.makedirs(os.path.join(self.folder.name, emotion))
            for i in range(2):
                cv2.imwrite(os.path.join(self.folder.name, emotion, f"{i}.png"), np.full((48, 48), 40 * i, np.uint8))
        model_page._file_lists.clear()
        self.patch = mock.patch.object(model_page, "test_folder", return_value=self.folder.name)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        model_page._file_lists.clear()
        self.folder.cleanup()

    def test_faces_are_classified_in_one_batch_like_the_camera(self):
        classifier = FakeClassifier()
        faces = model_page.try_model(8, classifier, random.Random(1))
        self.assertEqual(len(faces), 8)
        self.assertEqual(classifier.frame_shape, (48, 48 * 8, 3))                 # 8 faces side by side
        self.assertEqual(classifier.boxes[1], (48, 0, 48, 48))
        for face in faces:
            self.assertTrue(face["image"].startswith("data:image/png;base64,"))   # sent from memory
            self.assertEqual((face["predicted"], face["confidence"]), ("happy", 90))
            self.assertEqual(face["correct"], face["true"] == "happy")
            self.assertEqual(len(face["top3"]), 3)

    def test_nothing_is_written_to_disk(self):
        before = {os.path.join(r, f) for r, _, files in os.walk(self.folder.name) for f in files}
        model_page.try_model(8, FakeClassifier())
        after = {os.path.join(r, f) for r, _, files in os.walk(self.folder.name) for f in files}
        self.assertEqual(before, after)

    def test_no_dataset_gives_a_clear_message(self):
        with mock.patch.object(model_page, "test_folder", return_value=os.path.join(self.folder.name, "missing")):
            model_page._file_lists.clear()
            with self.assertRaises(FileNotFoundError):
                model_page.try_model(4, FakeClassifier())


class TestModelPageApp(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        self.client = app.test_client()
        self.client.post("/login", data={"email": "teacher@smartclassroom.local",
                                         "password": "tpass4821", "role": "Teacher"})

    def tearDown(self):
        config.DATABASE_PATH = self.saved
        self.folder.cleanup()

    def test_page_and_sidebar_link(self):
        page = self.client.get("/model").data.decode()
        self.assertIn("AI MODEL", page)
        self.assertIn("Try the model", page)
        if model_page.page_data()["report"]:
            self.assertIn("FER2013", page)
            self.assertIn("Confusion matrix", page)
        self.assertIn('href="/model"', self.client.get("/live").data.decode())   # 2026-11-25: own sidebar item again
        self.assertIn('href="/setup"', self.client.get("/live").data.decode())
        self.assertIn('href="/model"', self.client.get("/setup").data.decode())

    def test_try_api(self):
        faces = [{"correct": True}, {"correct": False}]
        with mock.patch.object(app_module, "get_model_classifier", return_value=FakeClassifier()), \
                mock.patch.object(app_module, "try_model", return_value=faces):
            answer = self.client.post("/api/model/try", headers=FETCH).get_json()
        self.assertEqual((answer["ok"], answer["correct"]), (True, 1))

    def test_model_that_cannot_load_gives_a_message(self):
        with mock.patch.object(app_module, "get_model_classifier", side_effect=OSError("file missing")):
            response = self.client.post("/api/model/try", headers=FETCH)
        self.assertEqual(response.status_code, 500)
        self.assertIn("could not be loaded", response.get_json()["message"])

    def test_switched_off(self):
        with mock.patch.object(config, "MODEL_PAGE", False):
            self.assertEqual(self.client.get("/model").status_code, 404)
            self.assertNotIn('href="/model"', self.client.get("/live").data.decode())

    def test_needs_login(self):
        self.assertEqual(app.test_client().get("/model").status_code, 302)


if __name__ == "__main__":
    unittest.main()
