# Tests for the online plan Step 3: privacy when the dashboard is opened from the internet
#  - the camera video is refused for tunnel visitors (server) and never requested by the page
#  - the live data has no face boxes; internet visitors still get numbers, charts and messages
#  - the student notice and Settings privacy say the camera never leaves the laptop
# Run from the project folder:  python -m unittest tests.test_online_privacy -v

import os
import tempfile
import unittest

import config
from app import app
from core.demo import DemoEngine
from database import db
from web.security import login_limiter

TEACHER = {"email": "teacher@smartclassroom.local", "password": "tpass4821", "role": "Teacher"}
TUNNEL = {"Cf-Connecting-Ip": "62.201.244.63", "Cf-Ray": "abc-ISU", "X-Forwarded-For": "62.201.244.63"}


def read_js(name):
    with open(os.path.join(config.BASE_DIR, "static", "js", name), encoding="utf-8") as f:
        return f.read()


class PrivacyTestCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = (config.DATABASE_PATH, config.ONLINE_MODE)
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        config.ONLINE_MODE = True
        db.init_db()
        self.engine = app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        login_limiter.failures.clear()
        self.online = app.test_client()
        self.online.post("/login", data=TEACHER, headers=TUNNEL)
        self.laptop = app.test_client()
        self.laptop.post("/login", data=TEACHER)

    def tearDown(self):
        self.engine.stop_session()
        config.DATABASE_PATH, config.ONLINE_MODE = self.saved
        self.folder.cleanup()


class TestCameraStaysOnTheLaptop(PrivacyTestCase):
    def test_camera_stream_refused_for_internet_visitors(self):
        self.engine.start_session()
        self.assertEqual(self.online.get("/video_feed", headers=TUNNEL).status_code, 403)
        self.assertEqual(self.laptop.get("/video_feed").status_code, 200)        # the laptop screen: yes

    def test_the_page_never_asks_for_the_camera_online(self):
        online_page = self.online.get("/live", headers=TUNNEL).data.decode()
        self.assertIn("const REMOTE_VIEWER = true;", online_page)
        self.assertIn('id="labels-btn" data-edit type="button" hidden', online_page)   # no camera buttons
        self.assertIn("const REMOTE_VIEWER = false;", self.laptop.get("/live").data.decode())
        js = read_js("live_monitor.js")
        guard = js.index("if (REMOTE_VIEWER)")
        self.assertLess(guard, js.index("image.src = `/video_feed"))           # checked before the stream starts

    def test_numbers_without_face_boxes(self):
        self.engine.start_session()
        data = self.online.get("/api/live", headers=TUNNEL).get_json()
        self.assertIn("stats", data)                                           # numbers, charts, messages: yes
        self.assertIn("insights", data)
        for student in data["students"]:
            self.assertNotIn("box", student)                                   # no face position on the internet
        self.assertNotIn("image", str(data.keys()))


class TestTexts(PrivacyTestCase):
    def test_student_notice_says_online_is_numbers_only(self):
        notice = self.laptop.get("/evaluation/notice").data.decode()
        self.assertIn("The camera picture never leaves the classroom laptop", notice)

    def test_settings_privacy_switch(self):
        settings = self.laptop.get("/settings").data.decode()
        self.assertIn("The camera video never leaves the laptop", settings)


if __name__ == "__main__":
    unittest.main()
