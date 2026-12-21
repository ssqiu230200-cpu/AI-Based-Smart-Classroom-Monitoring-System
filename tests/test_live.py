# Tests for the Live Monitor page and its data addresses (app.py), using demo mode
# Run from the project folder:  python -m unittest discover tests -v

import os
import tempfile
import time
import unittest

import config
from app import app
from core.demo import DemoEngine
from database import db

FETCH = {"X-Requested-With": "fetch"}       # header that live_monitor.js sends with every POST


class TestLiveMonitor(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.real_db_path = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()
        self.engine = DemoEngine(seed=0)
        app.config["TESTING"] = True
        app.config["ENGINE"] = self.engine
        self.client = app.test_client()

    def tearDown(self):
        self.engine.stop_session()
        config.DATABASE_PATH = self.real_db_path
        self.folder.cleanup()

    def login(self):
        self.client.post("/login", data={"email": "teacher@smartclassroom.local",
                                         "password": "tpass4821", "role": "Teacher"})

    def test_data_needs_login(self):
        self.assertEqual(self.client.get("/api/live").status_code, 401)
        self.assertEqual(self.client.get("/video_feed").status_code, 401)
        self.assertEqual(self.client.post("/api/session/start", headers=FETCH).status_code, 401)

    def test_live_page_loads(self):
        self.login()
        page = self.client.get("/live")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"LIVE MONITOR", page.data)
        self.assertIn(b"Participating students", page.data)
        self.assertIn(b"live_monitor.js", page.data)

    def test_start_and_stop_session(self):
        self.login()
        self.assertFalse(self.client.get("/api/live").get_json()["running"])

        started = self.client.post("/api/session/start", headers=FETCH).get_json()
        self.assertTrue(started["running"])
        time.sleep(1.5)
        data = self.client.get("/api/live").get_json()
        self.assertGreater(data["stats"]["total"], 0)
        self.assertEqual(len(data["students"]), data["stats"]["total"])
        for key in ["camera", "stats", "students", "history", "settings", "active_alert", "alerts"]:
            self.assertIn(key, data)

        stopped = self.client.post("/api/session/stop", headers=FETCH).get_json()
        self.assertFalse(stopped["running"])
        self.assertIsNone(self.engine.latest_jpeg())

    def test_post_without_header_is_refused(self):
        # Another website cannot send our special header, so it cannot start a session
        self.login()
        self.assertEqual(self.client.post("/api/session/start").status_code, 403)
        self.assertFalse(self.engine.running)

    def test_unknown_session_action(self):
        self.login()
        self.assertEqual(self.client.post("/api/session/explode", headers=FETCH).status_code, 404)

    def test_labels_toggle(self):
        self.login()
        self.client.post("/api/labels", json={"show": False}, headers=FETCH)
        self.assertFalse(self.client.get("/api/live").get_json()["settings"]["show_labels"])
        self.client.post("/api/labels", json={"show": True}, headers=FETCH)
        self.assertTrue(self.client.get("/api/live").get_json()["settings"]["show_labels"])

    def test_video_feed_sends_jpeg_pictures(self):
        self.login()
        self.engine.start_session()
        time.sleep(1)
        response = self.client.get("/video_feed", buffered=False)
        self.assertTrue(response.mimetype.startswith("multipart/x-mixed-replace"))
        first_part = next(response.response)
        self.assertIn(b"Content-Type: image/jpeg", first_part)
        self.assertIn(b"\xff\xd8", first_part)                 # JPEG start marker
        response.close()

    def test_no_caching_of_live_data(self):
        self.login()
        self.assertEqual(self.client.get("/api/live").headers["Cache-Control"], "no-store")


if __name__ == "__main__":
    unittest.main()
