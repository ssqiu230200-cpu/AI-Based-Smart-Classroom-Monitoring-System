# Tests for login / logout (app.py + database/db.py), using a temporary database
# Run from the project folder:  python -m unittest discover tests -v

import os
import tempfile
import unittest

import config
from app import app
from core.demo import DemoEngine
from database import db


class TestLogin(unittest.TestCase):
    def setUp(self):
        # Use a fresh temporary database for every test (the real one is not touched)
        self.folder = tempfile.TemporaryDirectory()
        self.real_db_path = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()
        app.config["TESTING"] = True
        app.config["ENGINE"] = DemoEngine(seed=0)      # not started - only needed for the page
        self.client = app.test_client()

    def tearDown(self):
        config.DATABASE_PATH = self.real_db_path
        self.folder.cleanup()

    def login(self, email="teacher@smartclassroom.local", password="tpass4821", role="Teacher", **extra):
        return self.client.post("/login", data={"email": email, "password": password, "role": role, **extra})

    def test_login_page_loads(self):
        response = self.client.get("/login")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Welcome back", response.data)

    def test_pages_need_login(self):
        for page in ["/live", "/alerts", "/settings"]:
            response = self.client.get(page)
            self.assertEqual(response.status_code, 302)
            self.assertIn("/login", response.headers["Location"])

    def test_wrong_password_shows_error(self):
        response = self.login(password="wrong")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Wrong email or password", response.data)
        self.assertEqual(self.client.get("/live").status_code, 302)    # still not logged in

    def test_unknown_email_shows_error(self):
        self.assertIn(b"Wrong email or password", self.login(email="nobody@school.edu").data)

    def test_correct_login_opens_live_monitor(self):
        response = self.login()
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/live"))
        page = self.client.get("/live")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Demo Teacher", page.data)

    def test_email_is_not_case_sensitive(self):
        self.assertEqual(self.login(email="  Teacher@SmartClassroom.local ").status_code, 302)

    def test_role_comes_from_the_account(self):
        # 2026-11-24: no role choice on the Login page - a role sent by an old form is ignored
        response = self.login(role="Administrator")
        self.assertTrue(response.headers["Location"].endswith("/live"))           # still the Teacher account
        admin = self.login(email="admin@smartclassroom.local", password="apass4821")
        self.assertEqual(admin.status_code, 302)

    def test_logout_returns_to_login(self):
        self.login()
        response = self.client.post("/logout")
        self.assertTrue(response.headers["Location"].endswith("/login"))
        self.assertEqual(self.client.get("/live").status_code, 302)

    def test_passwords_are_hashed(self):
        with db.connect() as connection:
            stored = connection.execute("SELECT password_hash FROM users").fetchall()
        for row in stored:
            self.assertNotIn("tpass4821", row["password_hash"])
            self.assertNotIn("apass4821", row["password_hash"])

    def test_remember_me_keeps_cookie(self):
        with_remember = self.login(remember="1").headers.get("Set-Cookie", "")
        self.assertIn("Expires=", with_remember)
        self.client.post("/logout")
        without = self.login().headers.get("Set-Cookie", "")
        self.assertNotIn("Expires=", without)

    def test_next_page_only_inside_site(self):
        ok = self.client.post("/login?next=/alerts", data={"email": "teacher@smartclassroom.local",
                                                           "password": "tpass4821", "role": "Teacher"})
        self.assertTrue(ok.headers["Location"].endswith("/alerts"))
        self.client.post("/logout")
        evil = self.client.post("/login?next=//evil.example", data={"email": "teacher@smartclassroom.local",
                                                                    "password": "tpass4821", "role": "Teacher"})
        self.assertTrue(evil.headers["Location"].endswith("/live"))

    def test_change_password(self):
        user = db.check_login("teacher@smartclassroom.local", "tpass4821")
        db.change_password(user["id"], "new-pass-456")
        self.assertIsNone(db.check_login("teacher@smartclassroom.local", "tpass4821"))
        self.assertIsNotNone(db.check_login("teacher@smartclassroom.local", "new-pass-456"))


if __name__ == "__main__":
    unittest.main()
