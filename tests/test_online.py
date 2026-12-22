# Tests for the online plan Step 1: viewing from the internet through a secure tunnel (config.ONLINE_MODE)
#  - tunnel visitors are recognised by the Cloudflare headers (they arrive from 127.0.0.1)
#  - ONLINE_MODE off: tunnel requests are refused; on: login is still required
#  - the camera video is never sent to tunnel visitors (privacy)
#  - online mode refuses to start while an account has a default password
#  - wrong passwords from the internet are counted per real address (they never lock out the laptop)
# Run from the project folder:  python -m unittest tests.test_online -v

import os
import sys
import tempfile
import unittest
from unittest import mock

import config
import app as dashboard
from app import app
from core.demo import DemoEngine
from web import online
from database import db
from web.security import login_limiter

TEACHER = {"email": "teacher@smartclassroom.local", "password": "tpass4821", "role": "Teacher"}
TUNNEL = {"Cf-Connecting-Ip": "62.201.244.63", "Cf-Ray": "a53d3078fd59f74e-ISU", "X-Forwarded-For": "62.201.244.63"}


class OnlineTestCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = (config.DATABASE_PATH, config.ONLINE_MODE)
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        self.client = app.test_client()
        login_limiter.failures.clear()          # wrong-password counts are kept in memory between tests

    def tearDown(self):
        config.DATABASE_PATH, config.ONLINE_MODE = self.saved
        self.folder.cleanup()


class TestTunnelVisitors(OnlineTestCase):
    def test_off_by_default(self):
        self.assertFalse(self.saved[1])                                   # config.py: ONLINE_MODE = False

    def test_tunnel_refused_when_online_mode_is_off(self):
        config.ONLINE_MODE = False
        self.assertEqual(self.client.get("/login", headers=TUNNEL).status_code, 403)
        self.assertEqual(self.client.get("/login").status_code, 200)       # the laptop itself still works

    def test_login_still_required_online(self):
        config.ONLINE_MODE = True
        self.assertEqual(self.client.get("/login", headers=TUNNEL).status_code, 200)
        self.assertEqual(self.client.get("/api/live", headers=TUNNEL).status_code, 401)
        self.assertIn("/login", self.client.get("/live", headers=TUNNEL).headers["Location"])

    def test_camera_video_never_goes_online(self):
        config.ONLINE_MODE = True
        self.client.post("/login", data=TEACHER, headers=TUNNEL)
        self.assertEqual(self.client.get("/live", headers=TUNNEL).status_code, 200)     # numbers: yes
        self.assertEqual(self.client.get("/video_feed", headers=TUNNEL).status_code, 403)  # camera: never
        self.assertEqual(self.client.get("/video_feed").status_code, 200)              # on the laptop: yes

    def test_any_proxy_header_counts_as_internet(self):
        with app.test_request_context(headers={"X-Forwarded-For": "1.2.3.4"}):
            from flask import request
            self.assertTrue(online.is_remote(request))
        with app.test_request_context():
            from flask import request
            self.assertFalse(online.is_remote(request))


class TestSignIn(OnlineTestCase):
    def test_remote_sign_ins_are_logged_with_their_real_address(self):
        config.ONLINE_MODE = True
        self.client.post("/login", data={**TEACHER, "password": "wrong-1"}, headers=TUNNEL)
        event = db.recent_login_events()[0]
        self.assertEqual(event["address"], "62.201.244.63 (online)")
        self.assertFalse(event["success"])

    def test_wrong_passwords_from_the_internet_do_not_lock_the_laptop(self):
        config.ONLINE_MODE = True
        for i in range(config.MAX_LOGIN_ATTEMPTS * 4 + 1):                # many tries from one internet address
            self.client.post("/login", data={"email": f"x{i}@a.b", "password": "no", "role": "Teacher"},
                             headers=TUNNEL)
        laptop = app.test_client()
        laptop.post("/login", data=TEACHER)
        self.assertEqual(laptop.get("/live").status_code, 200)              # the laptop can still sign in


class TestStartOnline(OnlineTestCase):
    def test_refused_with_default_passwords(self):
        config.ONLINE_MODE = True
        self.assertEqual(len(online.accounts_with_default_password()), 2)
        with mock.patch("sys.argv", ["app.py"]), mock.patch.object(dashboard, "serve") as run:
            self.assertEqual(dashboard.main(), 2)
        run.assert_not_called()                                           # nothing went online

    def test_start_online_lists_what_to_fix(self):
        sys.path.insert(0, os.path.join(config.BASE_DIR, "tools", "dashboard"))
        import start_online
        config.ONLINE_MODE = False
        found = " ".join(start_online.problems())
        self.assertIn("ONLINE_MODE = True", found)
        self.assertIn("default password", found)

    def test_allowed_after_changing_the_passwords(self):
        for user in db.list_users():
            db.change_password(user["id"], "a-new-pass-123")
        self.assertEqual(online.accounts_with_default_password(), [])


if __name__ == "__main__":
    unittest.main()
