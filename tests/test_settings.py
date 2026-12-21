# Tests for Step 8: Settings & Help page (saving to SQLite, applied live, password, camera test)
# Run from the project folder:  python -m unittest discover tests -v

import os
import tempfile
import unittest

import config
from app import app
from core.demo import DemoEngine
from database import db

FETCH = {"X-Requested-With": "fetch"}
# "demo" as source: the tests run without a camera and without TensorFlow
GOOD = {"threshold": 40, "trigger_seconds": 60, "sound": True, "camera_source": "demo",
        "name": "Ms Sarya", "email": "sarya@university.edu"}


class TestSettings(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.real_db_path = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()
        self.engine = DemoEngine(seed=0)
        app.config["ENGINE"] = self.engine
        app.config["TESTING"] = True
        self.client = app.test_client()
        self.client.post("/login", data={"email": "teacher@smartclassroom.local",
                                         "password": "tpass4821", "role": "Teacher"})

    def tearDown(self):
        config.DATABASE_PATH = self.real_db_path
        self.folder.cleanup()

    def save(self, **changes):
        return self.client.post("/api/settings", json={**GOOD, **changes}, headers=FETCH)

    def test_page_loads_with_saved_values(self):
        page = self.client.get("/settings")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Alert settings", page.data)
        self.assertIn(b"Report a problem", page.data)
        self.assertNotIn(b'id="weekly-body"', page.data)            # the weekly report moved to Records (2026-11-23)
        # camera choices include demo mode only when it is switched on (config.DEMO_MODE)
        self.assertEqual(b"Demo mode \xc2\xb7 simulated classroom" in page.data, config.DEMO_MODE)
        self.assertIn(b'value="25"', page.data)                      # default threshold

    def test_defaults_before_anything_is_saved(self):
        self.assertEqual(db.get_settings(), db.DEFAULT_SETTINGS)

    def test_save_stores_and_applies_live(self):
        response = self.save()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["ok"])
        saved = db.get_settings()
        self.assertEqual((saved["threshold"], saved["trigger_seconds"], saved["sound"], saved["camera_source"]),
                         (40, 60, True, "demo"))
        # Applied to the running engine at once
        self.assertEqual(self.engine.alert_monitor.threshold, 40)
        self.assertEqual(self.engine.alert_monitor.trigger_seconds, 60)
        self.assertTrue(self.engine.alert_sound)

    def test_save_updates_account(self):
        self.save()
        user = db.check_login("sarya@university.edu", "tpass4821")
        self.assertIsNotNone(user)
        self.assertEqual(user["name"], "Ms Sarya")

    def test_wrong_values_are_refused(self):
        for bad in [{"threshold": 3}, {"threshold": 75}, {"trigger_seconds": 45}, {"camera_source": "9"},
                    {"camera_source": "C:/Windows/secret.mp4"}, {"camera_source": "test_videos/missing.mp4"},
                    {"threshold": "abc"}, {"name": ""}, {"email": "not-an-email"},
                    {"email": "admin@smartclassroom.local"}]:
            response = self.save(**bad)
            self.assertEqual(response.status_code, 400, bad)
            self.assertFalse(response.get_json()["ok"])
        self.assertEqual(db.get_settings(), db.DEFAULT_SETTINGS)     # nothing was saved

    def test_settings_need_login_and_header(self):
        self.assertEqual(self.client.post("/api/settings", json=GOOD).status_code, 403)
        self.client.post("/logout")
        self.assertEqual(self.save().status_code, 401)

    def test_change_password(self):
        def change(current, new, confirm):
            return self.client.post("/api/account/password", headers=FETCH,
                                    json={"current": current, "new": new, "confirm": confirm})
        self.assertEqual(change("wrong", "newpass123", "newpass123").status_code, 400)
        self.assertEqual(change("tpass4821", "short", "short").status_code, 400)
        self.assertEqual(change("tpass4821", "newpass123", "different1").status_code, 400)
        self.assertEqual(change("tpass4821", "newpass123", "newpass123").status_code, 200)
        self.assertIsNone(db.check_login("teacher@smartclassroom.local", "tpass4821"))
        self.assertIsNotNone(db.check_login("teacher@smartclassroom.local", "newpass123"))

    def test_camera_test_in_demo_mode(self):
        result = self.client.post("/api/camera/test", json={"camera_source": "demo"}, headers=FETCH).get_json()
        self.assertTrue(result["ok"])
        self.assertIn("Demo", result["message"])

    def test_missing_video_does_not_crash(self):
        # A video that does not exist is refused with a clear message (no crash)
        response = self.client.post("/api/camera/test", json={"camera_source": "test_videos/missing.mp4"},
                                    headers=FETCH)
        self.assertEqual(response.status_code, 400)
        self.assertIn("Unknown", response.get_json()["message"])


if __name__ == "__main__":
    unittest.main()
