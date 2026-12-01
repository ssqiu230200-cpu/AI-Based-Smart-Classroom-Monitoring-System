# Speed plan Step 2 (no delay): camera reader thread keeps only the newest picture, one camera user at a time,
# one lesson start at a time, no second dashboard. A FAKE camera is used (numbers as pictures, nothing saved).
# Run from the project folder:  python -m unittest tests.test_speed_step2 -v

import socket
import threading
import time
import unittest
from unittest import mock

import numpy as np

import config
from core import engine as E
from core.camera_reader import LatestFrameReader
from core.demo import DemoEngine


class FakeCamera:
    """Gives picture number 1, 2, 3 ... every `gap` seconds (a tiny array with the number in it)."""

    def __init__(self, gap=0.01, fail_after=None):
        self.gap, self.fail_after, self.count, self.released = gap, fail_after, 0, False

    def read(self):
        time.sleep(self.gap)
        self.count += 1
        if self.fail_after and self.count > self.fail_after:
            return False, None
        return True, np.full((2, 2, 3), self.count % 256, np.uint8)

    def isOpened(self):
        return not self.released

    def get(self, prop):
        return 0

    def set(self, prop, value):
        return True

    def release(self):
        self.released = True


class TestLatestFrameReader(unittest.TestCase):
    def test_always_the_newest_picture_never_the_same_twice(self):
        camera = FakeCamera(gap=0.01)
        reader = LatestFrameReader(camera)
        try:
            ok, first = reader.read()
            self.assertTrue(ok)
            time.sleep(0.2)                                    # "slow AI": ~20 new pictures arrive meanwhile
            ok, newest = reader.read()
            self.assertTrue(ok)
            self.assertGreaterEqual(int(newest[0, 0, 0]) - int(first[0, 0, 0]), 10)   # old ones were dropped
            self.assertGreater(reader.dropped, 5)
            ok, again = reader.read()                          # waits for a NEW picture
            self.assertNotEqual(int(again[0, 0, 0]), int(newest[0, 0, 0]))
            self.assertLess(reader.frame_age, 0.5)
        finally:
            reader.release()
        self.assertTrue(camera.released)
        self.assertFalse(reader._thread.is_alive())

    def test_camera_stops_sending(self):
        reader = LatestFrameReader(FakeCamera(gap=0.005, fail_after=3), timeout=1)
        try:
            results = [reader.read()[0] for _ in range(6)]
        finally:
            reader.release()
        self.assertIn(False, results)
        self.assertFalse(reader.isOpened())

    def test_reader_keeps_no_copy_after_handing_over(self):
        reader = LatestFrameReader(FakeCamera(gap=0.05))
        try:
            reader.read()
            self.assertIsNone(reader._frame)                   # privacy: the reader holds no extra picture
        finally:
            reader.release()


class TestOneCameraUser(unittest.TestCase):
    @mock.patch.object(config, "ONE_CAMERA_LOCK", True)      # tests the switch ON, whatever config.py says
    def test_second_user_is_refused(self):
        with E.camera_free() as first:
            self.assertTrue(first)
            with E.camera_free() as second:
                self.assertFalse(second)
            ok, message = E.check_camera(0)                    # Test camera while the camera is in use
            self.assertFalse(ok)
            self.assertIn("busy", message)
        with E.camera_free() as again:
            self.assertTrue(again)                             # free again afterwards

    def test_switch_off_means_no_lock(self):
        with mock.patch.object(config, "ONE_CAMERA_LOCK", False):
            with E.camera_free() as first, E.camera_free() as second:
                self.assertTrue(first and second)

    @mock.patch.object(config, "CAPTURE_THREAD", True)
    def test_engine_uses_the_reader_for_a_camera_not_for_a_video(self):
        engine = E.CameraEngine.__new__(E.CameraEngine)          # no model needed for this check
        engine.lock = threading.Lock()
        engine.source = 0
        with mock.patch.object(E, "open_camera", return_value=FakeCamera()):
            camera = engine._open_camera()
        self.assertIsInstance(camera, LatestFrameReader)
        camera.release()
        engine.source = "test_videos/x.mp4"
        with mock.patch.object(E, "open_camera", return_value=FakeCamera()):
            self.assertIsInstance(engine._open_camera(), FakeCamera)
        engine.source = 0
        with mock.patch.object(config, "CAPTURE_THREAD", False), \
                mock.patch.object(E, "open_camera", return_value=FakeCamera()):
            self.assertIsInstance(engine._open_camera(), FakeCamera)   # switch off: as before


class TestOneLessonStart(unittest.TestCase):
    @mock.patch.object(config, "ONE_CAMERA_LOCK", True)
    def test_two_start_clicks_at_once_start_one_loop(self):
        class Counting(DemoEngine):
            runs = 0

            def _run(self):
                Counting.runs += 1
                while self.running:
                    time.sleep(0.01)

        engine = Counting(seed=0)
        clicks = [threading.Thread(target=engine.start_session) for _ in range(5)]
        for c in clicks:
            c.start()
        for c in clicks:
            c.join()
        time.sleep(0.1)
        engine.stop_session()
        self.assertEqual(Counting.runs, 1)


class TestSecondDashboard(unittest.TestCase):
    def test_already_running_is_found(self):
        import app
        with socket.socket() as server:
            server.bind(("127.0.0.1", 0))
            server.listen(1)
            port = server.getsockname()[1]
            self.assertTrue(app.already_running(port))
        self.assertFalse(app.already_running(port))


if __name__ == "__main__":
    unittest.main()
