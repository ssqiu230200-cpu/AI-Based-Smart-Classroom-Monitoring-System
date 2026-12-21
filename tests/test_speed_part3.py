# Tests for speed Part 3 (2026-11-21): the speed-ups must not change what the dashboard shows or does.
# Run from the project folder:  python -m unittest tests.test_speed_part3 -v

import os
import tempfile
import unittest
from unittest import mock

from werkzeug.security import generate_password_hash

import config
from database import db


class TestDefaultPasswordCheck(unittest.TestCase):
    """Change 1 (Dec 2026 version): the "still the first password?" check compares the password HASH with the hash
    saved at the first start - instant, and no password is written in the code."""

    def setUp(self):
        folder = tempfile.mkdtemp()
        self.patch = mock.patch.object(config, "DATABASE_PATH", os.path.join(folder, "t.db"))
        self.patch.start()
        db.init_db()

    def tearDown(self):
        self.patch.stop()

    def account(self, i=0):
        return db.get_user_by_email(db.DEFAULT_ACCOUNTS[i]["email"])

    def test_first_password_found(self):
        self.assertTrue(db.uses_default_password(self.account(0)))
        self.assertTrue(db.uses_default_password(self.account(1)))

    def test_changed_password_is_not_default(self):
        old = self.account(0)
        changed = {"email": old["email"], "password_hash": generate_password_hash("A-new-password-7")}
        self.assertFalse(db.uses_default_password(changed))                            # new hash -> not default
        self.assertTrue(db.uses_default_password(old))

    def test_no_slow_password_check(self):
        with mock.patch("database.db.passwords.verify") as check:
            db.uses_default_password(self.account(0))
            db.uses_default_password(self.account(0))
        check.assert_not_called()

    def test_own_email_never_default(self):
        self.assertFalse(db.uses_default_password({"email": "someone@school.edu", "password_hash": "x"}))


class TestFirstRunPasswords(unittest.TestCase):
    """No password in the code: a real first start makes a random password per account (or uses the environment)."""

    def test_random_outside_tests(self):
        # without the environment variable (tests/__init__.py sets a throwaway one when test_accounts.json is missing)
        with mock.patch.object(config, "RUNNING_TESTS", False), mock.patch.dict(os.environ):
            os.environ.pop(db.DEFAULT_ACCOUNTS[0]["password_env"], None)
            a, b = (db.first_run_password(db.DEFAULT_ACCOUNTS[0]) for _ in range(2))
        self.assertNotEqual(a, b)
        self.assertGreaterEqual(len(a), 12)

    def test_environment_variable_wins(self):
        account = db.DEFAULT_ACCOUNTS[1]
        with mock.patch.dict(os.environ, {account["password_env"]: "From-the-environment-9"}):
            self.assertEqual(db.first_run_password(account), "From-the-environment-9")

    def test_no_password_in_the_default_accounts(self):
        self.assertTrue(all("password" not in account for account in db.DEFAULT_ACCOUNTS))

    def test_first_start_shows_each_password_once_and_saves_only_hashes(self):
        folder = tempfile.mkdtemp()
        with mock.patch.object(config, "DATABASE_PATH", os.path.join(folder, "first.db")), \
                mock.patch.object(config, "RUNNING_TESTS", False):
            created = db.init_db()
            self.assertEqual(len(created), 2)
            for account in created:
                user = db.get_user_by_email(account["email"])
                self.assertTrue(db.passwords.verify(user["password_hash"], account["password"]))
                self.assertNotIn(account["password"], user["password_hash"])
            self.assertEqual(db.init_db(), [])                                           # second start: nothing new


class StalledEngine:
    """A camera that stopped sending new pictures (always the same small grey test picture, no face)."""
    running = True
    jpeg = b"\xff\xd8 grey test picture \xff\xd9"

    def latest_jpeg(self):
        return self.jpeg


class TestVideoStream(unittest.TestCase):
    """Change 2 (server): a stalled stream still sends something within ~1 s, so a closed page frees its thread."""

    def test_keepalive_when_camera_stalls(self):
        import time
        import app as dashboard
        engine = StalledEngine()
        with mock.patch.dict(dashboard.app.config, {"ENGINE": engine}):
            stream = dashboard.mjpeg_stream(engine)
            first = next(stream)
            start = time.monotonic()
            again = next(stream)                    # same picture again, after about 1 s (not never)
            waited = time.monotonic() - start
            stream.close()                          # = the page was closed: the generator ends at once
        self.assertEqual(first, again)
        self.assertLess(waited, dashboard.STREAM_KEEPALIVE_SECONDS + 0.5)
        self.assertGreaterEqual(waited, dashboard.STREAM_KEEPALIVE_SECONDS - 0.05)

    def test_stream_ends_when_lesson_stops(self):
        import app as dashboard
        engine = StalledEngine()
        with mock.patch.dict(dashboard.app.config, {"ENGINE": engine}):
            stream = dashboard.mjpeg_stream(engine)
            next(stream)
            engine.running = False
            self.assertEqual(list(stream), [])


class TestLivePageLeaves(unittest.TestCase):
    """Change 2 (page): Live Monitor closes the stream and stops its timers when it is left or hidden."""

    def read(self, name):
        with open(os.path.join(config.BASE_DIR, "static", "js", name), encoding="utf-8") as f:
            return f.read()

    def test_live_js(self):
        js = self.read("live_monitor.js")
        self.assertIn('addEventListener("pagehide"', js)
        self.assertIn("clearInterval(refreshTimer)", js)
        self.assertIn('addEventListener("visibilitychange"', js)
        self.assertIn("!document.hidden", js)          # no stream opened while the tab is hidden

    def test_common_and_observer(self):
        self.assertIn("clearInterval(coachTimer)", self.read("common.js"))
        self.assertIn('addEventListener("pagehide"', self.read("observer.js"))


class FakeCapture:
    """Stands in for cv2.VideoCapture (no camera is opened in the tests)."""
    made = []

    def __init__(self, source, backend=None, params=None):
        self.params, self.sets = params, []
        FakeCapture.made.append(self)

    def isOpened(self):
        return self.params is None or FakeCapture.accept_params

    def set(self, prop, value):
        self.sets.append((prop, value))
        return True

    def release(self):
        pass


class TestFastCameraOpen(unittest.TestCase):
    def setUp(self):
        FakeCapture.made = []
        FakeCapture.accept_params = True

    def open(self, fast):
        from core import engine
        with mock.patch.object(config, "FAST_CAMERA_OPEN", fast), mock.patch("cv2.VideoCapture", FakeCapture):
            return engine.open_camera(0)

    def test_off_is_as_before(self):
        camera = self.open(False)
        self.assertIsNone(camera.params)
        self.assertEqual(len(camera.sets), 2)          # width + height set after opening

    def test_on_gives_size_when_opening(self):
        camera = self.open(True)
        self.assertIn(config.FRAME_WIDTH, camera.params)
        self.assertIn(config.FRAME_HEIGHT, camera.params)
        self.assertEqual(len(FakeCapture.made), 1)

    def test_on_falls_back_when_refused(self):
        FakeCapture.accept_params = False
        camera = self.open(True)
        self.assertIsNone(camera.params)               # opened the old way
        self.assertEqual(len(FakeCapture.made), 2)

    def test_default_off_until_measured(self):
        self.assertFalse(config.FAST_CAMERA_OPEN)


class TestStaticCache(unittest.TestCase):
    """Change 4: CSS / JS kept by the browser, but every address carries the file date (newest file always)."""

    def test_versioned_address(self):
        import app as dashboard
        with dashboard.app.test_request_context():
            from flask import url_for
            address = url_for("static", filename="css/common.css")
        stamp = int(os.stat(os.path.join(dashboard.app.static_folder, "css", "common.css")).st_mtime)
        self.assertIn(f"v={stamp}", address)
        self.assertGreater(dashboard.app.config["SEND_FILE_MAX_AGE_DEFAULT"], 0)


if __name__ == "__main__":
    unittest.main()
