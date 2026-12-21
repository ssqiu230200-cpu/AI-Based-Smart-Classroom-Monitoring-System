# Tests: the camera picture never leaves the laptop when the dashboard is online
#  - the camera stream is refused for EVERY internet visitor (teacher, head of department, viewer),
#    while the lesson is running, and the laptop itself still gets it
#  - no camera picture (JPEG) and no face boxes in any data answer sent through the tunnel
# (moved here from the old phone-style test file when the iPhone app look was removed)
# Run from the project folder:  python -m unittest tests.test_online_camera -v

import os
import tempfile
import unittest

import config
from app import app
from core.demo import DemoEngine
from database import db
from web.security import login_limiter

ACCOUNTS = {
    "Teacher": {"email": "teacher@smartclassroom.local", "password": "tpass4821", "role": "Teacher"},
    "Administrator": {"email": "admin@smartclassroom.local", "password": "apass4821", "role": "Administrator"},
    "Viewer": {"email": "supervisor@uni.edu", "password": "viewer-pass-1", "role": "Viewer"},
}
TUNNEL = {"Cf-Connecting-Ip": "62.201.244.63", "Cf-Ray": "abc-ISU", "X-Forwarded-For": "62.201.244.63",
          "X-Forwarded-Proto": "https"}
JPEG_START = b"\xff\xd8"                     # every JPEG picture starts with these two bytes


class TestCameraRefusedOnline(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = (config.DATABASE_PATH, config.ONLINE_MODE)
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        config.ONLINE_MODE = True
        db.init_db()
        db.create_user("Supervisor", ACCOUNTS["Viewer"]["email"], ACCOUNTS["Viewer"]["password"], "Viewer")
        self.engine = app.config["ENGINE"] = DemoEngine(seed=0)
        self.engine.start_session()
        app.config["TESTING"] = True
        login_limiter.failures.clear()

    def tearDown(self):
        self.engine.stop_session()
        config.DATABASE_PATH, config.ONLINE_MODE = self.saved
        self.folder.cleanup()

    def online_client(self, role):
        client = app.test_client()
        client.post("/login", data=ACCOUNTS[role], headers=TUNNEL)
        return client

    def test_refused_for_every_role(self):
        for role in ACCOUNTS:
            response = self.online_client(role).get("/video_feed", headers=TUNNEL)
            self.assertEqual(response.status_code, 403, role)
            self.assertNotIn(JPEG_START, response.data, role)

    def test_refused_without_login(self):
        response = app.test_client().get("/video_feed", headers=TUNNEL)
        self.assertIn(response.status_code, (302, 401, 403))
        self.assertNotIn(JPEG_START, response.data)

    def test_laptop_still_sees_the_camera(self):
        laptop = app.test_client()
        laptop.post("/login", data=ACCOUNTS["Teacher"])
        self.assertEqual(laptop.get("/video_feed").status_code, 200)

    def test_online_mode_off_refuses_the_tunnel_completely(self):
        config.ONLINE_MODE = False
        for url in ("/login", "/live", "/video_feed", "/api/live"):
            self.assertEqual(app.test_client().get(url, headers=TUNNEL).status_code, 403, url)

    def test_no_picture_in_the_live_data(self):
        client = self.online_client("Viewer")
        for url in ("/api/live", "/api/alerts", "/api/coach/status"):
            response = client.get(url, headers=TUNNEL)
            self.assertEqual(response.status_code, 200, url)
            self.assertNotIn(b"data:image", response.data, url)
            self.assertNotIn(b'"box"', response.data, url)                    # no face positions either


if __name__ == "__main__":
    unittest.main()
