# Tests for v1.3.0 saved login (student's decisions 2026-12-08):
#  - the Login form works with the browser's password manager (Chrome / Edge "Save password" + fill in)
#  - "Remember me on this computer": unchecked by default; ticked = signed in for 12 hours on that browser,
#    then sign in again; not ticked = signed out after 30 minutes without activity (as before)
#  - Logout ends a remembered session; Review captures still ask for the password again
#  - the launchers open http://localhost (the same address in both editions, so the saved password fills in)
# Run from the project folder:  python -m unittest tests.test_saved_login -v

import os
import re
import tempfile
import time
import unittest
from unittest import mock

import config
from app import app
from core.demo import DemoEngine
from tests.test_capture_review import ReviewTestCase
from tests.test_capture_database import TEACHER as CAPTURE_TEACHER
from database import db

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EMAIL = "teacher@smartclassroom.local"


def password():
    return db.first_run_password(next(a for a in db.DEFAULT_ACCOUNTS if a["email"] == EMAIL))


class LoginTestCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()
        app.config.update(ENGINE=DemoEngine(seed=0), TESTING=True)
        self.client = app.test_client()

    def tearDown(self):
        config.DATABASE_PATH = self.saved
        self.folder.cleanup()

    def login(self, remember=False):
        data = {"email": EMAIL, "password": password()}
        if remember:
            data["remember"] = "1"
        return self.client.post("/login", data=data)


class TestPasswordManagerForm(LoginTestCase):
    def test_real_post_form_with_username_and_current_password(self):
        page = self.client.get("/login").data.decode()
        form = re.search(r'<form method="post">(.*?)</form>', page, re.S)
        self.assertIsNotNone(form, "the sign-in form must be a real POST form")
        form = form.group(1)
        email = re.search(r"<input[^>]*id=\"email\"[^>]*>", form, re.S).group(0)
        for part in ('name="email"', 'type="email"', 'autocomplete="username"'):
            self.assertIn(part, email)
        secret = re.search(r"<input[^>]*id=\"password\"[^>]*>", form, re.S).group(0)
        for part in ('name="password"', 'type="password"', 'autocomplete="current-password"'):
            self.assertIn(part, secret)
        self.assertIn('type="submit"', form)

    def test_nothing_blocks_or_clears_autofill(self):
        page = self.client.get("/login").data.decode()
        self.assertNotIn('autocomplete="off"', page)
        self.assertNotIn('autocomplete="new-password"', page)
        scripts = "\n".join(re.findall(r"<script[^>]*>(.*?)</script>", page, re.S))
        self.assertNotRegex(scripts, r"password[^;\n]*\.value\s*=")       # no script empties the fields
        self.assertNotIn("readonly", re.search(r"<input[^>]*id=\"password\"[^>]*>", page, re.S).group(0))

    def test_checkbox_unchecked_with_the_new_text(self):
        page = self.client.get("/login").data.decode()
        box = re.search(r'<input type="checkbox" name="remember"[^>]*>', page).group(0)
        self.assertNotIn("checked", box)
        self.assertIn("Remember me on this computer", page)

    def test_successful_login_redirects(self):
        # the browser offers "Save password" after a POST that leads to another page
        response = self.login()
        self.assertEqual(response.status_code, 302)


class TestRememberMe(LoginTestCase):
    def test_remembered_cookie_lasts_12_hours(self):
        cookie = self.login(remember=True).headers.get("Set-Cookie", "")
        self.assertIn("Expires=", cookie)
        self.assertEqual(config.REMEMBER_ME_HOURS, 12)
        self.assertEqual(app.permanent_session_lifetime.total_seconds(), 12 * 3600)

    def test_not_remembered_is_a_browser_session_cookie(self):
        self.assertNotIn("Expires=", self.login().headers.get("Set-Cookie", ""))

    def test_remembered_survives_more_than_30_minutes_idle(self):
        start = time.time()
        with mock.patch("time.time", return_value=start):
            self.login(remember=True)
        with mock.patch("time.time", return_value=start + 3 * 3600):          # 3 hours later, no activity
            self.assertEqual(self.client.get("/live").status_code, 200)

    def test_remembered_ends_after_12_hours(self):
        start = time.time()
        with mock.patch("time.time", return_value=start):
            self.login(remember=True)
        with mock.patch("time.time", return_value=start + 11 * 3600):         # still inside the 12 hours
            self.assertEqual(self.client.get("/live").status_code, 200)
        with mock.patch("time.time", return_value=start + 12 * 3600 + 60):    # used all the time: still ends
            self.assertEqual(self.client.get("/live").status_code, 302)

    def test_not_remembered_signed_out_after_30_minutes(self):
        start = time.time()
        with mock.patch("time.time", return_value=start):
            self.login()
        with mock.patch("time.time", return_value=start + (config.IDLE_TIMEOUT_MINUTES + 1) * 60):
            self.assertEqual(self.client.get("/live").status_code, 302)

    def test_logout_ends_the_remembered_session(self):
        self.login(remember=True)
        self.assertEqual(self.client.get("/live").status_code, 200)
        self.client.get("/logout")
        self.client.post("/logout")
        self.assertEqual(self.client.get("/live").status_code, 302)


class TestReviewStillAsksThePassword(ReviewTestCase):
    def test_remembered_login_still_asks_before_review(self):
        client = app.test_client()
        client.post("/login", data={**CAPTURE_TEACHER, "remember": "1"})
        page = client.get("/review").data.decode()
        self.assertIn("Enter your password again", page)
        self.assertEqual(client.get(f"/captures/{self.mine}/photo").status_code, 403)


class TestSameAddressInBothEditions(unittest.TestCase):
    def test_localhost_is_opened(self):
        self.assertEqual(config.BROWSER_HOST, "localhost")
        for path in (("scripts", "open_dashboard.bat"), ("scripts", "start_camera.bat"), ("scripts", "start_demo.bat"),
                     ("maintenance", "portable_files", "_portable", "launcher", "start.py")):
            full = os.path.join(ROOT, *path)
            if not os.path.exists(full):               # the portable launcher template is not in every edition
                continue
            with open(full, encoding="utf-8") as f:
                text = f.read()
            self.assertIn("localhost", text, path)
            code = "\n".join(l for l in text.splitlines() if not l.strip().startswith(("#", "rem", "::")))
            self.assertNotRegex(code, r"start\s+(\"\"\s+)?http://127\.0\.0\.1", path)


class TestLocalhostIsFast(unittest.TestCase):
    """v1.3.0 speed fix: http://localhost tries ::1 (IPv6) first on Windows; without a listener there every new
    connection waited about 2 s. The server also listens on ::1 (this computer only) when IPv6 is available."""

    def test_listens_on_ipv6_loopback_too(self):
        import app as app_module
        import socket
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        addresses = app_module.listen_addresses("127.0.0.1", port)
        self.assertTrue(addresses.startswith(f"127.0.0.1:{port}"))
        if socket.has_ipv6:
            try:
                with socket.socket(socket.AF_INET6) as probe:
                    probe.bind(("::1", port))
                ipv6 = True
            except OSError:
                ipv6 = False
            self.assertEqual(f"[::1]:{port}" in addresses, ipv6)
        self.assertIn(f"[::1]", app_module.listen_addresses("0.0.0.0", port) if socket.has_ipv6 else "[::1]")
        self.assertNotIn("::1", app_module.listen_addresses("192.168.1.5", port))   # other hosts: unchanged


if __name__ == "__main__":
    unittest.main()
