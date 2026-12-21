# Tests for 2026-11-24 (login + Setup tab):
#  1. login without a role choice: the role comes from the stored account; each role lands on its own page
#  2. bcrypt for new / changed passwords; an older scrypt password keeps working and is upgraded on login;
#     plain-text passwords are migrated once (the same password still works); routes are protected
#  3. the login diamond is the 22 Nov version (icons.crystal), not the later 3D / picture versions
#  4-7. ONE "Setup" tab (AI Model + Camera + 4 status items), old addresses lead there, Accepted cases merged
# Run from the project folder:  python -m unittest tests.test_fix7 -v

import os
import sqlite3
import tempfile
import time
import unittest
from unittest import mock

from werkzeug.security import generate_password_hash

import config
from web import passwords
from database import db

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEACHER = {"email": "teacher@smartclassroom.local", "password": "tpass4821"}
ADMIN = {"email": "admin@smartclassroom.local", "password": "apass4821"}


class AppCase(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "t.db")
        patch = mock.patch.object(config, "DATABASE_PATH", self.path)
        patch.start()
        self.addCleanup(patch.stop)
        db.init_db()
        import app as dashboard
        from core.demo import DemoEngine
        from web.security import login_limiter
        login_limiter.failures.clear()
        dashboard.app.config["ENGINE"] = DemoEngine(seed=0)
        dashboard.app.config["TESTING"] = True
        self.app = dashboard.app

    def login(self, account):
        client = self.app.test_client()
        return client, client.post("/login", data=account)

    def visible(self, response):
        return response.data.decode().split("window.I18N")[0]


class TestLoginWithoutRole(AppCase):
    def test_no_role_field(self):
        page = self.visible(self.app.test_client().get("/login"))
        self.assertNotIn('name="role"', page)
        self.assertIn('name="email"', page)

    def test_role_from_the_account(self):
        _, teacher = self.login(TEACHER)
        self.assertTrue(teacher.headers["Location"].endswith("/live"))
        _, admin = self.login(ADMIN)
        self.assertTrue(admin.headers["Location"].endswith("/records/department-week"))
        db.create_user("Viewer One", "viewer@uni.edu", "Viewer-pass-1", "Viewer")
        _, viewer = self.login({"email": "viewer@uni.edu", "password": "Viewer-pass-1"})
        self.assertTrue(viewer.headers["Location"].endswith("/records"))

    def test_a_role_sent_by_an_old_form_is_ignored(self):
        _, answer = self.login({**ADMIN, "role": "Teacher"})                  # the stored role wins
        self.assertTrue(answer.headers["Location"].endswith("/records/department-week"))

    def test_wrong_email_or_password_clear_message(self):
        for account in ({**TEACHER, "password": "nope"}, {"email": "nobody@uni.edu", "password": "tpass4821"}):
            _, answer = self.login(account)
            self.assertEqual(answer.status_code, 200)
            self.assertIn("Wrong email or password. Please try again.", self.visible(answer))

    def test_user_made_on_the_manage_page_logs_in(self):
        client, _ = self.login(ADMIN)
        added = client.post("/api/users", headers={"X-Requested-With": "fetch"},
                            json={"name": "New Teacher", "email": "new@uni.edu", "password": "New-teacher-1", "role": "Teacher"})
        self.assertTrue(added.get_json()["ok"])
        self.assertTrue(passwords.is_bcrypt(db.get_user_by_email("new@uni.edu")["password_hash"]))
        _, answer = self.login({"email": "new@uni.edu", "password": "New-teacher-1"})
        self.assertTrue(answer.headers["Location"].endswith("/live"))


class TestPasswords(AppCase):
    def stored(self, email):
        return db.get_user_by_email(email)["password_hash"]

    def test_new_passwords_are_bcrypt_never_plain(self):
        for account in (TEACHER, ADMIN):
            value = self.stored(account["email"])
            self.assertTrue(passwords.is_bcrypt(value))
            self.assertNotIn(account["password"], value)

    def test_old_scrypt_password_still_works_and_is_upgraded(self):
        with db.connect() as connection:
            connection.execute("UPDATE users SET password_hash = ? WHERE email = ?",
                               (generate_password_hash("tpass4821"), TEACHER["email"]))
        self.assertTrue(self.stored(TEACHER["email"]).startswith("scrypt:"))
        self.assertIsNotNone(db.check_login(TEACHER["email"], "tpass4821"))
        self.assertTrue(passwords.is_bcrypt(self.stored(TEACHER["email"])))            # same password, new hash
        self.assertIsNotNone(db.check_login(TEACHER["email"], "tpass4821"))
        self.assertIsNone(db.check_login(TEACHER["email"], "wrong"))

    def test_plain_text_migration_keeps_the_password(self):
        connection = sqlite3.connect(self.path)
        connection.execute("UPDATE users SET password_hash = 'apass4821' WHERE email = ?", (ADMIN["email"],))
        connection.commit()
        connection.close()
        db.init_db()                                                                  # the one-time migration
        self.assertTrue(passwords.is_bcrypt(self.stored(ADMIN["email"])))
        self.assertIsNotNone(db.check_login(ADMIN["email"], "apass4821"))

    def test_long_passwords_fully_used(self):
        stored = passwords.hash_password("a" * 80 + "1")
        self.assertTrue(passwords.verify(stored, "a" * 80 + "1"))
        self.assertFalse(passwords.verify(stored, "a" * 80 + "2"))                   # bcrypt alone would say True


class TestProtectedRoutes(AppCase):
    def test_no_page_without_login_and_no_admin_page_for_teachers(self):
        rules = sorted({r.rule for r in self.app.url_map.iter_rules()
                        if "GET" in r.methods and "<" not in r.rule and not r.rule.startswith("/static")})
        anonymous = self.app.test_client()
        self.assertEqual([u for u in rules if anonymous.get(u).status_code == 200], ["/login", "/privacy"])
        teacher, _ = self.login(TEACHER)
        for url in ("/manage", "/records/department-week", "/health", "/api/health"):
            self.assertEqual(teacher.get(url).status_code, 403, url)


class TestDiamond(unittest.TestCase):
    def test_login_uses_the_22_nov_diamond(self):
        with open(os.path.join(ROOT, "templates", "login.html"), encoding="utf-8") as f:
            login = f.read()
        self.assertIn('icons.crystal("login-a", "crystal crystal-large")', login)
        self.assertIn('icons.crystal("login-b", "crystal crystal-small")', login)
        self.assertNotIn("crystal3d", login)
        self.assertNotIn("crystal.webp", login)
        with open(os.path.join(ROOT, "static", "css", "gold.css"), encoding="utf-8") as f:
            gold = f.read()
        self.assertNotIn(".crystal-large {", gold)                                    # common.css + theme.css only


class TestSetupTab(AppCase):
    def test_one_tab_with_status_model_and_camera(self):
        for account in (TEACHER, ADMIN):
            client, _ = self.login(account)
            page = self.visible(client.get("/setup"))
            for part in ('id="setup-status"', 'id="st-camera"', 'id="st-model"', 'id="st-database"', 'id="st-capture"',
                         'id="subtab-model"', 'id="subtab-camera"', 'id="check-camera"', "0.55", "30 s per face"):
                self.assertIn(part, page, part)
            self.assertIn('href="/setup"', page)
            # 2026-11-25 (student): AI Model is an own sidebar item again, linked from Setup too
            # (v1.3.1: Camera setup removed - the same check is the Camera tab here)
            for full in ('href="/model"', 'id="setup-full-pages"'):
                self.assertIn(full, page, full)
            self.assertNotIn('href="/camera-setup"', page)
            self.assertNotIn('href="/accepted"', page)
        self.assertIn('id="lan-switch"', page)                                        # head of department only
        self.assertIn('href="/health"', page)                                          # System health: head only

    def test_full_pages_are_back(self):
        """2026-11-25 (student): the full pages as before Fix 7, at their old addresses."""
        client, _ = self.login(ADMIN)
        self.assertTrue(client.get("/camera-setup").headers["Location"].endswith("/setup#camera"))   # v1.3.1
        health = client.get("/health")
        self.assertEqual(health.status_code, 200)
        self.assertNotIn("setup-status", self.visible(health))
        model = client.get("/model")
        self.assertEqual(model.status_code, 200)
        teacher, _ = self.login(TEACHER)
        self.assertEqual(teacher.get("/camera-setup").status_code, 302)                # v1.3.1: -> Setup
        self.assertNotIn('href="/health"', self.visible(teacher.get("/live")))       # still head of department only

    def test_accepted_cases_merged_into_review(self):
        with mock.patch.object(config, "CAPTURE_CRITICAL", True):
            client, _ = self.login(ADMIN)
            self.assertIn("/review", client.get("/accepted").headers["Location"])


if __name__ == "__main__":
    unittest.main()
