# Tests for the languages Step 2: choosing English / کوردی / Bahasa Melayu
#  - on the Login page (saved in the "lang" cookie for one year)
#  - in the account after login (users.language), and in Settings & Help
# Run from the project folder:  python -m unittest discover tests -v

import json
import os
import tempfile
import unittest

import config
from app import app
from core.demo import DemoEngine
from database import db

TEACHER = {"email": "teacher@smartclassroom.local", "password": "tpass4821", "role": "Teacher"}
FETCH = {"X-Requested-With": "fetch"}


class LanguageTestCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        self.client = app.test_client()

    def tearDown(self):
        config.DATABASE_PATH = self.saved
        self.folder.cleanup()

    def teacher(self):
        return db.get_user_by_email(TEACHER["email"])

    def page_lang(self, url="/live"):
        page = self.client.get(url).data.decode()
        start = page.index("window.I18N = ") + len("window.I18N = ")
        return json.loads(page[start:page.index(";\n", start)])["lang"]

    def lang_cookie(self):
        cookie = self.client.get_cookie("lang")
        return cookie.value if cookie else None


class TestLoginPage(LanguageTestCase):
    def test_three_languages_each_in_its_own_language(self):
        page = self.client.get("/login").data.decode()
        for code, name in (("en", "English"), ("ckb", "کوردی"), ("ms", "Bahasa Melayu")):
            self.assertIn(f'value="{code}" lang="{code}"', page)
            self.assertIn(f">{name}</button>", page)
        self.assertIn('dir="rtl"', page)                          # the Kurdish name is right-to-left

    def test_choice_is_saved_in_a_cookie_for_one_year(self):
        response = self.client.post("/language", data={"lang": "ckb", "next": "/login"})
        self.assertEqual(response.status_code, 302)
        header = response.headers["Set-Cookie"]
        self.assertIn("lang=ckb", header)
        self.assertIn("Max-Age=31536000", header)                 # 365 days
        self.assertIn("HttpOnly", header)
        self.assertEqual(self.lang_cookie(), "ckb")
        self.assertIn('value="ckb" lang="ckb" dir="rtl"\n                class="active"', self.client.get("/login").data.decode())

    def test_unknown_language_becomes_english(self):
        self.client.post("/language", data={"lang": "xx"})
        self.assertEqual(self.lang_cookie(), "en")

    def test_only_links_inside_the_website(self):
        response = self.client.post("/language", data={"lang": "ms", "next": "https://evil.example/"})
        self.assertTrue(response.headers["Location"].endswith("/login"))

    def test_cookie_notice_names_the_language_cookie(self):
        page = self.client.get("/login").data.decode()
        self.assertIn("&#34;lang&#34;, remembers your language for one year.", page)
        self.client.post("/language", data={"lang": "ms"})
        self.assertIn("mengingati bahasa anda selama satu tahun", self.client.get("/login").data.decode())


class TestAccount(LanguageTestCase):
    def test_language_chosen_before_login_is_saved_in_the_account(self):
        self.client.post("/language", data={"lang": "ms"})
        self.client.post("/login", data=TEACHER)
        self.assertEqual(self.teacher()["language"], "ms")
        self.assertEqual(self.page_lang(), "ms")

    def test_the_account_language_wins_over_the_cookie(self):
        db.set_language(self.teacher()["id"], "ckb")
        self.client.post("/login", data=TEACHER)                 # no cookie chosen on this computer
        self.client.set_cookie("lang", "en")
        self.assertEqual(self.page_lang(), "ckb")
        self.assertEqual(self.lang_cookie(), "ckb")               # the cookie follows the account

    def test_changing_the_language_after_login(self):
        self.client.post("/login", data=TEACHER)
        self.client.post("/language", data={"lang": "ckb", "next": "/live"})
        self.assertEqual(self.teacher()["language"], "ckb")
        self.assertEqual(self.page_lang(), "ckb")

    def test_settings_page_saves_the_language(self):
        self.client.post("/login", data=TEACHER)
        page = self.client.get("/settings").data.decode()
        self.assertIn('id="language"', page)
        self.assertIn(">کوردی</option>", page)
        body = {"threshold": 25, "trigger_seconds": 60, "sound": False, "camera_source": "demo",   # no camera needed
                "name": "Demo Teacher", "email": TEACHER["email"], "language": "ms"}
        answer = self.client.post("/api/settings", json=body, headers=FETCH).get_json()
        self.assertTrue(answer["ok"])
        self.assertTrue(answer["reload"])                         # the page is drawn again in the new language
        self.assertEqual(self.teacher()["language"], "ms")
        self.assertEqual(self.lang_cookie(), "ms")

    def test_logout_keeps_the_language_on_the_login_page(self):
        self.client.post("/language", data={"lang": "ckb"})
        self.client.post("/login", data=TEACHER)
        self.client.post("/logout")
        self.assertIn('class="active" aria-current="true">کوردی', self.client.get("/login").data.decode())

    def test_english_is_the_default(self):
        self.client.post("/login", data=TEACHER)
        self.assertEqual(self.page_lang(), "en")
        self.assertIsNone(self.teacher()["language"])


class TestRightToLeft(LanguageTestCase):
    """Step 3: right-to-left layout and the Kurdish font only for ckb."""

    def check(self, url, lang, rtl):
        page = self.client.get(url).data.decode()
        self.assertIn(f'<html lang="{lang}" dir="{"rtl" if rtl else "ltr"}">', page, url)
        self.assertEqual("css/rtl.css" in page, rtl, url)
        self.assertEqual("fonts/fonts_arabic.css" in page, rtl, url)     # v1.0.1: bundled Noto Sans Arabic (offline)

    def test_only_kurdish_is_right_to_left(self):
        for lang, rtl in (("en", False), ("ms", False), ("ckb", True)):
            self.client.post("/language", data={"lang": lang})
            self.check("/login", lang, rtl)

    def test_every_page_after_login(self):
        self.client.post("/language", data={"lang": "ckb"})
        self.client.post("/login", data=TEACHER)
        for url in ("/live", "/alerts", "/model", "/settings", "/evaluation"):
            self.check(url, "ckb", True)
        db.set_language(self.teacher()["id"], "ms")
        self.check("/live", "ms", False)


if __name__ == "__main__":
    unittest.main()
