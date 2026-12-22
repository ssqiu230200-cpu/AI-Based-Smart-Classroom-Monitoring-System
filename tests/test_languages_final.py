# Tests for the languages Step 7: the final checks of the three languages
#  - every page opens in English, Kurdish (ckb) and Bahasa Melayu (ms); dir="rtl" only for Kurdish
#  - no missing keys: every key used in the templates and JavaScript exists, in every language
#  - placeholders: every translation has the same {values} as the English text; none are left on a page
#  - fallback: a text missing in a language is shown in English (never empty, never a key name)
#  - language saved in the cookie and in the account
#  - "English left over": every message the Python code makes is translated
# (tools\translations\check_english_left.py does the same for the pages in a real browser)
# Run from the project folder:  python -m unittest tests.test_languages_final -v

import glob
import json
import os
import re
import sys
import tempfile
import unittest

import config
from app import app
from core.demo import DemoEngine
from core.engagement import EMOTIONS, ENGAGEMENT_MAP
from web import i18n
from database import db

ADMIN = {"email": "admin@smartclassroom.local", "role": "Administrator"}
PAGES = ["/live", "/alerts", "/model", "/settings", "/evaluation", "/manage", "/evaluation/notice",
         "/evaluation/sus/print", "/reports/weekly/print"]
LANGS = ("en", "ckb", "ms")
FOLDER = os.path.join(config.BASE_DIR, "translations")


def read(name):
    with open(os.path.join(FOLDER, name), encoding="utf-8") as f:
        return json.load(f)


def values_in(text):
    """The {values} of a text (without the bold / link / file-name markers; {b} alone is a value)."""
    names = set(re.findall(r"\{([a-z_]+)\}", text))
    names -= {"link", "code"}
    if "{/b}" in text:
        names.discard("b")
    return names


def used_keys():
    """Every t("...") key in the templates and every T("...") / THtml("...") key in the JavaScript."""
    keys = set()
    for path in glob.glob(os.path.join(config.BASE_DIR, "templates", "*.html")):
        with open(path, encoding="utf-8") as f:
            keys |= set(re.findall(r"""\bt\(\s*["']([a-z_]+\.[a-z0-9_]+)["']""", f.read()))
    for path in glob.glob(os.path.join(config.BASE_DIR, "static", "js", "*.js")):
        with open(path, encoding="utf-8") as f:
            keys |= set(re.findall(r"""\bT(?:Html)?\(\s*["'`]([a-z_]+\.[a-z0-9_]+)["'`]""", f.read()))
    # keys made from data in the JavaScript: T(`common.${emotion}`), T(`common.${level}`)
    keys |= {f"common.{e}" for e in EMOTIONS} | {f"common.{level.lower()}" for level in set(ENGAGEMENT_MAP.values())}
    return keys


class TestKeys(unittest.TestCase):
    def test_every_used_key_exists_in_every_language(self):
        keys = used_keys()
        self.assertGreater(len(keys), 300)
        for lang in LANGS:
            texts = read(f"{lang}.json")
            missing = sorted(k for k in keys if not texts.get(k, "").strip())
            self.assertEqual(missing, [], lang)

    def test_all_languages_have_the_same_keys(self):
        english = read("en.json")
        for lang in ("ckb", "ms"):
            self.assertEqual(set(read(f"{lang}.json")), set(english), lang)

    def test_placeholders_are_the_same(self):
        english = read("en.json")
        for lang in ("ckb", "ms"):
            for key, text in read(f"{lang}.json").items():
                self.assertEqual(values_in(text), values_in(english[key]), f"{lang} {key}")

    def test_fallback_to_english(self):
        texts = i18n.load()
        saved = texts["ckb"].pop("live.start_session")
        try:
            self.assertEqual(str(i18n.t("live.start_session", "ckb")), "Start session")     # English, not empty
            self.assertEqual(i18n.js_texts("ckb")["live.start_session"], "Start session")
        finally:
            texts["ckb"]["live.start_session"] = saved
        self.assertEqual(str(i18n.t("live.no_such_key_here", "ms")), "No such key here")  # never "live.no_..."

    def test_every_code_message_is_translated(self):
        sys.path.insert(0, os.path.join(config.BASE_DIR, "tools", "translations"))
        import check_english_left as check
        malay_words = {w.lower() for text in read("ms.json").values() for w in check.LATIN_WORD.findall(text)}
        samples = sorted(set(check.message_samples()))
        self.assertGreater(len(samples), 200)
        for lang in ("ckb", "ms"):
            left = [m for m in samples if check.english_left(i18n.translate(m, lang), lang, {m}, malay_words)]
            self.assertEqual(left, [], lang)


class TestPages(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        self.client = app.test_client()
        password = db.first_run_password(next(a for a in db.DEFAULT_ACCOUNTS if a["email"] == ADMIN["email"]))
        self.client.post("/login", data={**ADMIN, "password": password})
        self.admin = db.get_user_by_email(ADMIN["email"])

    def tearDown(self):
        config.DATABASE_PATH = self.saved
        self.folder.cleanup()

    def test_every_page_opens_in_every_language(self):
        for lang in LANGS:
            db.set_language(self.admin["id"], lang)
            for url in PAGES:
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200, (lang, url))
                page = response.data.decode()
                direction = "rtl" if lang == "ckb" else "ltr"
                self.assertIn(f'<html lang="{lang}" dir="{direction}">', page, (lang, url))
                # no value left unfilled, no key name shown, nothing escaped twice ("&amp;amp;" shows as "&amp;")
                body = re.sub(r"<script.*?</script>", "", page, flags=re.S)
                self.assertNotIn("&amp;amp;", body, (lang, url))
                self.assertNotRegex(body, r"&amp;(lt|gt|quot|#\d+);", (lang, url))
                self.assertNotRegex(body, r"\{(n|total|pct|a|b|t|tip|emotion|level|time|week|label)\}", (lang, url))
                self.assertNotRegex(body, r">\s*(common|live|alerts|settings|model|eval|manage|login)\.[a-z0-9_]+\s*<",
                                    (lang, url))
        login = app.test_client()
        for lang in LANGS:
            login.post("/language", data={"lang": lang})
            self.assertIn(f'dir="{"rtl" if lang == "ckb" else "ltr"}"', login.get("/login").data.decode()[:300])

    def test_language_is_saved_in_cookie_and_account(self):
        self.client.post("/language", data={"lang": "ms", "next": "/live"})
        self.assertEqual(db.get_user(self.admin["id"])["language"], "ms")
        self.assertEqual(self.client.get_cookie("lang").value, "ms")
        self.assertIn('<html lang="ms" dir="ltr">', self.client.get("/live").data.decode())


if __name__ == "__main__":
    unittest.main()
