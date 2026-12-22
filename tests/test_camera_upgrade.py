# Tests for the camera & detection upgrade (every part has a switch in config.py; off = as before)
#  1. tiles only every TILE_EVERY_N_SECONDS, small tile faces remembered in between, never counted twice
#  2. Camera Setup Assistant: numbers + advice only, no picture; login, viewer and lesson rules
#  3. lighting: camera lock (fake camera), CLAHE only for dark faces in "dark" mode
#  4. stronger tracking: ID kept ~2.5 s, no ID taken by a bigger face, passers-by not counted
# Run from the project folder:  python -m unittest tests.test_camera_upgrade -v

import os
import tempfile
import unittest
from unittest import mock

import cv2
import numpy as np

import config
from app import app
from core import camera_check
from models import classifier as classifier_module
from models import detector as detector_module
from core import engine as engine_module
from core.demo import DemoEngine
from core.tracker import CentroidTracker
from database import db
from web.security import login_limiter

SMALL = ((100, 100, 24, 24, 0.9), [(108, 108), (116, 108), (112, 113), (109, 118), (115, 118)])
BIG_TILE_FACE = ((400, 100, 90, 90, 0.9), None)


class TestTilesEveryNSeconds(unittest.TestCase):
    def detector(self):
        d = detector_module.FaceDetector.__new__(detector_module.FaceDetector)
        d.method, d.last_landmarks, d.last_too_small = "yunet", [], 0
        d._tile_faces, d._tile_time, d._tile_busy = [], -1e9, False
        import threading
        d._tile_lock, d._tile_model = threading.Lock(), None
        d._detect_yunet = mock.Mock(return_value=[((600, 300, 80, 80, 0.95), None)])
        d._detect_tiles = mock.Mock(return_value=[SMALL, BIG_TILE_FACE])
        return d

    def test_tiles_only_every_n_seconds_and_small_faces_remembered(self):
        frame = np.zeros((720, 1280, 3), np.uint8)
        d = self.detector()
        with mock.patch.multiple(config, TILED_DETECTION=True, TILE_EVERY_N_SECONDS=2.0, TILE_IN_BACKGROUND=False), \
                mock.patch.object(detector_module.time, "monotonic", side_effect=[100.0, 100.5, 101.0, 102.1]):
            first = d.detect(frame)
            second = d.detect(frame)
            third = d.detect(frame)
            fourth = d.detect(frame)
        self.assertEqual(d._detect_tiles.call_count, 2)                # at 100.0 and 102.1 only
        for faces in (first, second, third, fourth):
            self.assertIn((100, 100, 24, 24, 0.9), faces)              # the small face on EVERY frame
            self.assertNotIn((400, 100, 90, 90, 0.9), faces)           # big tile faces are not remembered
        self.assertEqual(len(second), 2)                               # normal face + remembered small face

    def test_remembered_face_not_counted_twice(self):
        d = self.detector()
        d._detect_yunet.return_value = [((101, 101, 25, 25, 0.8), None)]      # normal detection found it too
        with mock.patch.multiple(config, TILED_DETECTION=True, TILE_EVERY_N_SECONDS=2.0, TILE_IN_BACKGROUND=False):
            faces = d.detect(np.zeros((720, 1280, 3), np.uint8))
        self.assertEqual(len(faces), 1)

    def test_every_frame_and_off_as_before(self):
        d = self.detector()
        with mock.patch.multiple(config, TILED_DETECTION=True, TILE_EVERY_N_SECONDS=0):
            d.detect(np.zeros((720, 1280, 3), np.uint8))
            d.detect(np.zeros((720, 1280, 3), np.uint8))
        self.assertEqual(d._detect_tiles.call_count, 2)
        d = self.detector()
        with mock.patch.object(config, "TILED_DETECTION", False):
            self.assertEqual(len(d.detect(np.zeros((720, 1280, 3), np.uint8))), 1)
        d._detect_tiles.assert_not_called()


class TestStrongTracking(unittest.TestCase):
    def run_frames(self, frames, strong=True):
        with mock.patch.object(config, "STRONG_TRACKING", strong):
            tracker = CentroidTracker()
            out = [tracker.update(boxes, now=t) for t, boxes in frames]
            counted = [t.id for t in tracker.tracks if CentroidTracker.counted(t)]
        return tracker, out, counted

    def test_off_is_the_old_tracker(self):
        with mock.patch.object(config, "STRONG_TRACKING", False):
            tracker = CentroidTracker()
            a = tracker.update([(100, 100, 50, 50)])
            b = tracker.update([(110, 100, 50, 50)])
            self.assertEqual(a[0].id, b[0].id)
            self.assertTrue(CentroidTracker.counted(a[0]))            # counted at once, as before

    def test_lost_face_keeps_its_id_for_about_2_seconds(self):
        seat = (300, 300, 80, 80)
        frames = [(i * 0.15, [seat]) for i in range(10)]                 # 1.5 s seen -> confirmed
        frames += [(1.5 + i * 0.15, []) for i in range(1, 14)]           # head down 2.0 s
        frames += [(3.6, [(300, 330, 80, 80)])]                          # comes back a bit lower
        tracker, out, counted = self.run_frames(frames)
        self.assertEqual(out[-1][0].id, out[0][0].id)
        self.assertEqual(tracker.next_number, 2)                         # no new student

    def test_forgotten_after_the_keep_time(self):
        frames = [(i * 0.15, [(300, 300, 80, 80)]) for i in range(10)] + [(5.0, [])]
        tracker, _, _ = self.run_frames(frames)
        self.assertEqual(tracker.tracks, [])

    def test_bigger_face_never_takes_an_id_and_passers_by_not_counted(self):
        seat = (300, 300, 80, 80)
        frames = [(i * 0.15, [seat]) for i in range(10)]
        # someone walks past: a much bigger face crossing the student's place (the student is hidden)
        frames += [(1.5 + i * 0.15, [(150 + 60 * i, 260, 170, 170)]) for i in range(8)]
        frames += [(2.9, [seat])]
        tracker, out, counted = self.run_frames(frames)
        student = out[0][0].id
        self.assertTrue(all(o[0].id != student for o in out[10:18]))   # the walker never got S01
        self.assertEqual(out[-1][0].id, student)                        # the student is S01 again
        self.assertEqual(counted, [student])                             # the walker is not counted

    def test_new_face_counted_after_confirmation(self):
        frames = [(i * 0.2, [(500, 300, 60, 60)]) for i in range(7)]
        with mock.patch.object(config, "STRONG_TRACKING", True):
            tracker = CentroidTracker()
            states = []
            for t, boxes in frames:
                track = tracker.update(boxes, now=t)[0]
                states.append(CentroidTracker.counted(track))
        self.assertEqual(states[:5], [False] * 5)                        # 0.0-0.8 s: not yet
        self.assertTrue(states[-1])                                      # 1.2 s: a student


class TestLighting(unittest.TestCase):
    def test_clahe_modes(self):
        dark = np.full((48, 48), 40, np.uint8)
        dark[10:20, 10:30] = 60
        normal = np.random.default_rng(0).integers(90, 200, (48, 48)).astype(np.uint8)
        with mock.patch.object(config, "CLAHE_DARK_BELOW", 80):
            self.assertIs(classifier_module.light_fix(dark, "off"), dark)
            self.assertIs(classifier_module.light_fix(normal, "dark"), normal)          # normal faces untouched
            self.assertFalse(np.array_equal(classifier_module.light_fix(dark, "dark"), dark))
            self.assertFalse(np.array_equal(classifier_module.light_fix(normal, "always"), normal))
        self.assertEqual(config.CLAHE_MODE in ("off", "dark", "always"), True)

    def test_camera_lock_and_unlock(self):
        camera = mock.Mock()
        camera.get.return_value = 4000.0
        camera.set.return_value = True
        self.assertEqual(engine_module.lock_camera(camera), {"exposure": True, "white_balance": True, "focus": True})
        props = [c.args[0] for c in camera.set.call_args_list]
        for prop in (cv2.CAP_PROP_AUTO_EXPOSURE, cv2.CAP_PROP_AUTO_WB, cv2.CAP_PROP_AUTOFOCUS):
            self.assertIn(prop, props)
        camera.reset_mock()
        engine_module.unlock_camera(camera)
        self.assertEqual(camera.set.call_count, 3)

    def test_camera_that_refuses_changes_nothing_breaks(self):
        camera = mock.Mock()
        camera.get.return_value = 0.0
        camera.set.return_value = False
        self.assertEqual(engine_module.lock_camera(camera), {"exposure": False, "white_balance": False, "focus": False})


def picture_with_faces(light=1.0, blur=0):
    from tools.camera.synthetic_classroom import graded_classroom
    picture, boxes, _ = graded_classroom(seed=0, row_sizes=[70, 60, 50])
    picture = np.clip(picture.astype(np.float32) * light, 0, 255).astype(np.uint8)
    if blur:
        picture = cv2.GaussianBlur(picture, (0, 0), blur)
    return picture


class FakeCamera:
    def __init__(self, picture, frames=6):
        self.picture, self.left = picture, frames

    def isOpened(self):
        return True

    def read(self):
        if self.left == 0:
            return False, None
        self.left -= 1
        return True, self.picture.copy()

    def release(self):
        pass


# The YuNet face detector is a separate download (not in the public repository): these checks need it
YUNET_PRESENT = os.path.exists(config.YUNET_PATH)


@unittest.skipUnless(YUNET_PRESENT, "face_detection_yunet.onnx not downloaded (see README)")
class TestSetupCheck(unittest.TestCase):
    def check(self, picture):
        return camera_check.run_check(FakeCamera(picture), detector_module.FaceDetector("yunet"), seconds=5)

    def test_good_room(self):
        r = self.check(picture_with_faces())
        self.assertGreaterEqual(r["faces"], 10)
        self.assertEqual(r["lighting"], "good")
        self.assertEqual(r["near"] + r["far"], r["faces"])
        self.assertNotIn("too_dark", r["advice"])

    def test_dark_room_and_no_faces(self):
        self.assertIn("too_dark", self.check(picture_with_faces(light=0.3))["advice"])
        r = self.check(np.full((720, 1280, 3), 120, np.uint8))
        self.assertEqual((r["faces"], r["advice"][0]), (0, "no_faces"))

    def test_blurry_picture(self):
        self.assertIn("blurry", self.check(picture_with_faces(blur=3))["advice"])

    def test_backlight_rule(self):
        frame = {"faces": 5, "near": 5, "far": 0, "too_small": 0, "picture_light": 180.0, "face_light": [70.0] * 5,
                 "around": [200.0] * 5, "sharpness": [0.5] * 5, "pitch": [0.0] * 5}
        self.assertEqual(camera_check.summary([frame] * 10, 1.0, 1280, 720)["lighting"], "backlight")

    def test_camera_position_rules(self):
        frame = {"faces": 5, "near": 5, "far": 0, "too_small": 0, "picture_light": 120.0, "face_light": [120.0] * 5,
                 "around": [120.0] * 5, "sharpness": [0.5] * 5, "pitch": [-25.0] * 5}
        self.assertIn("raise_camera", camera_check.summary([frame] * 10, 1.0, 1280, 720)["advice"])
        frame["pitch"] = [35.0] * 5
        self.assertIn("lower_camera", camera_check.summary([frame] * 10, 1.0, 1280, 720)["advice"])

    def test_only_numbers_in_the_answer(self):
        r = self.check(picture_with_faces())
        for value in r.values():
            self.assertIsInstance(value, (int, float, str, list, type(None)))
        self.assertTrue(all(isinstance(a, str) for a in r["advice"]))


class TestSetupPage(unittest.TestCase):
    def setUp(self):
        if not YUNET_PRESENT and self._testMethodName == "test_real_check_numbers_only_nothing_saved":
            self.skipTest("face_detection_yunet.onnx not downloaded (see README)")
        self.folder = tempfile.TemporaryDirectory()
        self.saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()
        db.create_user("Supervisor", "supervisor@uni.edu", "viewer-pass-1", "Viewer")
        self.engine = app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        login_limiter.failures.clear()

    def tearDown(self):
        self.engine.stop_session()
        config.DATABASE_PATH = self.saved
        self.folder.cleanup()

    def client(self, email, password, role):
        client = app.test_client()
        client.post("/login", data={"email": email, "password": password, "role": role})
        return client

    def teacher(self):
        return self.client("teacher@smartclassroom.local", "tpass4821", "Teacher")

    def post(self, client):
        return client.post("/api/camera/setup-check", json={}, headers={"X-Requested-With": "fetch"})

    def test_page_needs_login_and_works_for_teacher_and_head(self):
        self.assertEqual(app.test_client().get("/camera-setup").status_code, 302)
        self.assertEqual(self.post(app.test_client()).status_code, 401)
        # v1.3.1: the separate page was removed - old links open the Camera tab of Setup (same check)
        head = self.client("admin@smartclassroom.local", "apass4821", "Administrator")
        for client in (self.teacher(), head):
            answer = client.get("/camera-setup")
            self.assertEqual(answer.status_code, 302)
            self.assertTrue(answer.headers["Location"].endswith("/setup#camera"))
            self.assertIn(b'id="check-camera"', client.get("/setup").data)
            self.assertNotIn(b'href="/camera-setup"', client.get("/setup").data)
            self.assertNotIn(b'href="/camera-setup"', client.get("/live").data)      # not in the menu

    def test_viewer_cannot_run_the_check(self):
        viewer = self.client("supervisor@uni.edu", "viewer-pass-1", "Viewer")
        self.assertEqual(self.post(viewer).status_code, 403)
        self.assertTrue(viewer.get("/camera-setup").headers["Location"].endswith("/live"))   # no Setup page

    def test_demo_and_running_lesson(self):
        self.assertEqual(self.post(self.teacher()).get_json()["reason"], "demo")
        self.engine.is_demo, self.engine.source, self.engine.classifier = False, 0, None
        self.engine.start_session()
        self.assertEqual(self.post(self.teacher()).get_json()["reason"], "lesson_running")

    def test_real_check_numbers_only_nothing_saved(self):
        self.engine.is_demo, self.engine.source, self.engine.classifier = False, 0, None
        before = set(os.listdir("."))
        with mock.patch.object(engine_module, "open_camera", return_value=FakeCamera(picture_with_faces())):
            answer = self.post(self.teacher()).get_json()
        self.assertTrue(answer["ok"])
        self.assertGreaterEqual(answer["faces"], 10)
        self.assertNotIn("image", " ".join(answer))
        self.assertEqual(set(os.listdir(".")), before)                    # no file created


if __name__ == "__main__":
    unittest.main()
