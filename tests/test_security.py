# Tests for the security of the university dashboard: cookies, CSRF, lockout,
# inactivity sign-out, password rules, security headers, sign-in log, secret key
# Run from the project folder:  python -m unittest discover tests -v

import os
import re
import tempfile
import time
import unittest

import config
from app import app
from core.demo import DemoEngine
from web import security
from database import db
from web.security import login_limiter, password_problem

FETCH = {"X-Requested-With": "fetch"}
TEACHER = {"email": "teacher@smartclassroom.local", "password": "tpass4821", "role": "Teacher"}


class SecurityTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.real_db_path = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()
        login_limiter.reset()
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        app.config["CHECK_CSRF_IN_TESTS"] = True          # test the real form protection
        self.client = app.test_client()

    def tearDown(self):
        app.config["CHECK_CSRF_IN_TESTS"] = False
        login_limiter.reset()
        config.DATABASE_PATH = self.real_db_path
        self.folder.cleanup()

    def token(self, page="/login"):
        """The hidden CSRF token from a page, like a browser would send it back."""
        html = self.client.get(page).get_data(as_text=True)
        return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)

    def login(self, **changes):
        return self.client.post("/login", data={**TEACHER, "csrf_token": self.token(), **changes})

    # ---------- cookies ----------

    def test_login_cookie_is_protected(self):
        cookie = self.login().headers.get("Set-Cookie", "")
        self.assertIn(f"{config.SESSION_COOKIE_NAME}=", cookie)
        self.assertIn("HttpOnly", cookie)                  # JavaScript cannot read it
        self.assertIn("SameSite=Lax", cookie)              # not sent from other websites' forms

    def test_cookie_notice_until_accepted(self):
        self.assertIn(b"essential cookies", self.client.get("/login").data)
        self.client.set_cookie("cookie_notice", "ok")
        self.assertNotIn(b"essential cookies", self.client.get("/login").data)

    # ---------- CSRF ----------

    def test_login_form_needs_token(self):
        without = self.client.post("/login", data=TEACHER)
        self.assertEqual(without.status_code, 400)
        self.assertEqual(self.login().status_code, 302)

    def test_logout_form_needs_token(self):
        self.login()
        self.assertEqual(self.client.post("/logout").status_code, 400)
        self.assertEqual(self.client.get("/live").status_code, 200)            # still signed in
        self.client.post("/logout", data={"csrf_token": self.token("/live")})
        self.assertEqual(self.client.get("/live").status_code, 302)

    # ---------- wrong passwords ----------

    def test_account_locked_after_too_many_wrong_passwords(self):
        for _ in range(config.MAX_LOGIN_ATTEMPTS):
            self.assertIn(b"Wrong email or password", self.login(password="wrong-1").data)
        locked = self.login()                                                  # even the right password
        self.assertEqual(locked.status_code, 200)
        self.assertIn(b"sign-in is paused", locked.data)
        login_limiter.reset()                                                  # after the waiting time
        self.assertEqual(self.login().status_code, 302)

    def test_sign_ins_are_logged(self):
        self.login(password="wrong-1")
        self.login()
        events = db.recent_login_events()
        self.assertEqual([bool(e["success"]) for e in events], [True, False])

    # ---------- inactivity ----------

    def test_signed_out_after_inactivity(self):
        self.login()
        with self.client.session_transaction() as s:
            s["last_seen"] = time.time() - config.IDLE_TIMEOUT_MINUTES * 60 - 5
        self.assertEqual(self.client.get("/live").status_code, 302)

    def test_remember_me_is_not_signed_out(self):
        self.login(remember="1")
        with self.client.session_transaction() as s:
            s["last_seen"] = time.time() - config.IDLE_TIMEOUT_MINUTES * 60 - 5
        self.assertEqual(self.client.get("/live").status_code, 200)

    # ---------- passwords ----------

    def test_password_rules(self):
        self.assertIsNotNone(password_problem("short1"))
        self.assertIsNotNone(password_problem("onlyletters"))
        self.assertIsNotNone(password_problem("12345678"))
        self.assertIsNotNone(password_problem("a@b.edu1", "a@b.edu1"))
        self.assertIsNone(password_problem("lesson2026"))

    def test_default_password_warning(self):
        # (the warning box is checked, not the words: every page also carries all texts for JavaScript)
        self.login()
        self.assertIn(b'class="security-warning"', self.client.get("/live").data)
        db.change_password(db.get_user_by_email(TEACHER["email"])["id"], "newpass2026")
        self.assertNotIn(b'class="security-warning"', self.client.get("/live").data)

    def test_passwords_are_hashed_not_stored(self):
        with db.connect() as connection:
            for row in connection.execute("SELECT password_hash FROM users"):
                self.assertTrue(row["password_hash"].startswith(("$2b$", "scrypt:", "pbkdf2:")))   # bcrypt since 2026-11-24

    # ---------- headers + secret key ----------

    def test_security_headers(self):
        response = self.client.get("/login")
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])
        self.login()
        self.assertEqual(self.client.get("/live").headers["Cache-Control"], "no-store")

    def test_secret_key_is_random_and_kept(self):
        real_key, real_file = config.SECRET_KEY, config.SECRET_KEY_FILE
        config.SECRET_KEY = None
        config.SECRET_KEY_FILE = os.path.join(self.folder.name, "instance", "secret_key.txt")
        try:
            first = security.secret_key()
            self.assertEqual(len(first), 64)                                   # 256 random bits
            self.assertEqual(security.secret_key(), first)                     # same key after a restart
        finally:
            config.SECRET_KEY, config.SECRET_KEY_FILE = real_key, real_file


if __name__ == "__main__":
    unittest.main()
