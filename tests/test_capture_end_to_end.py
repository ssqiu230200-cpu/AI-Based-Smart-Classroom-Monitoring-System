# Step 9 of "Critical emotion capture": one test of the WHOLE chain with the real parts -
#   camera loop (core/engine.py) -> YuNet -> tracker -> my CNN -> CaptureWatcher -> background worker
#   -> JPEG in memory -> encrypted -> database "pending"
# The "camera" is a classroom picture made in memory from FER2013 test faces of critical emotions
# (as in tools/speed/capture_fps_test.py). Nothing is written as a file; the database is a temporary copy.
# Run from the project folder:  python -m unittest tests.test_capture_end_to_end -v

import glob
import os
import time
import unittest
from unittest import mock

import cv2
import numpy as np

import config
from core import capture_rules
from tests.test_capture_database import DatabaseTestCase
from web import capture_service, capture_store
from database import db
from web.history import SessionSaver

HAS_DATA = bool(glob.glob(os.path.join(config.BASE_DIR, "dataset", "FER2013", "test", "sad", "*.jpg")))
HAS_MODEL = os.path.exists(config.MODEL_PATH)


class FakeCamera:
    """Gives the same classroom picture again and again (like a camera pointed at a still class)."""

    def __init__(self, picture):
        self.picture = picture

    def isOpened(self):
        return True

    def read(self):
        time.sleep(0.02)
        return True, self.picture.copy()

    def get(self, _):
        return 0

    def set(self, *_):
        return True

    def release(self):
        pass


@unittest.skipUnless(HAS_DATA and HAS_MODEL, "needs dataset/FER2013/test and the trained model")
class TestWholeChain(DatabaseTestCase):
    @classmethod
    def setUpClass(cls):
        from core.engine import CameraEngine
        from tools.speed.capture_fps_test import classroom_picture
        cls.picture = classroom_picture(10)
        cls.engine = CameraEngine(source=0)                 # real YuNet + real CNN (loaded once)

    def setUp(self):
        super().setUp()
        for patch in (mock.patch.object(config, "CAPTURE_CRITICAL", True),
                      mock.patch("core.engine.open_camera", lambda source: FakeCamera(self.picture))):
            patch.start()
            self.addCleanup(patch.stop)
        # Many chances on purpose: 3 s, lower confidence limit (the FER faces are small and soft)
        db.save_capture_settings({**capture_rules.DEFAULT_CAPTURE_SETTINGS, "min_seconds": 3, "min_confidence": 0.40})

    def run_lesson(self, informed, seconds):
        engine = self.engine
        engine.listener = saver = SessionSaver()
        engine.session_meta = {"teacher_id": self.teacher["id"], "class_id": 1, "students_informed": informed,
                               "capture_chosen": informed,          # the lecturer ticks the lesson box when informed
                               "class_allowed": informed}           # ... in a class the head of department allowed
        engine.capture_plan = capture_service.plan_for_lesson(informed, engine.is_demo, lecturer_chose=informed)
        files_before = set(os.listdir(config.BASE_DIR))
        engine.start_session()
        end = time.time() + seconds
        while time.time() < end and not (informed and capture_store.list_captures(lesson_id=saver.session_id)):
            time.sleep(0.5)
        time.sleep(1)
        engine.stop_session()
        capture_service.WORKER.wait()
        self.assertEqual(set(os.listdir(config.BASE_DIR)), files_before)          # no image file anywhere
        return saver.session_id

    def test_a_real_lesson_captures_only_face_crops(self):
        lesson = self.run_lesson(informed=True, seconds=40)
        rows = capture_store.list_captures(lesson_id=lesson)
        self.assertGreater(len(rows), 0, "no capture in 40 s")
        self.assertTrue(capture_store.students_informed(lesson))
        for row in rows:
            self.assertEqual(row["status"], "pending")
            self.assertIn(row["emotion"], ("sad", "angry", "fear", "disgust"))
            self.assertRegex(row["anon_id"], r"^S\d\d$")
            photo = cv2.imdecode(np.frombuffer(capture_store.get_photo(row["id"]), np.uint8), cv2.IMREAD_COLOR)
            self.assertEqual(photo.shape, (224, 224, 3))                         # one face crop, not the frame
        stored = self.raw("SELECT image_enc FROM critical_captures")[0]["image_enc"]
        self.assertNotEqual(stored[:2], b"\xff\xd8")                              # encrypted, not a plain JPEG

    def test_no_tick_no_capture(self):
        lesson = self.run_lesson(informed=False, seconds=8)
        self.assertEqual(capture_store.list_captures(lesson_id=lesson), [])
        self.assertFalse(self.engine.capture_watcher.active)


if __name__ == "__main__":
    unittest.main()
