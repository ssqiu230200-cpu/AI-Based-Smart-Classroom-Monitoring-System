# Tests for the three-language system (Step 1): English, Kurdish Sorani (ckb), Bahasa Melayu (ms)
# Run from the project folder:  python -m unittest discover tests -v

import json
import os
import re
import sys
import unittest
from unittest import mock

import config
from web import i18n

FOLDER = os.path.join(config.BASE_DIR, "translations")
sys.path.insert(0, os.path.join(config.BASE_DIR, "tools", "translations"))
import build_translations  # noqa: E402


def read(name):
    with open(os.path.join(FOLDER, name), encoding="utf-8") as f:
        return json.load(f)


class TestLanguageFiles(unittest.TestCase):
    def test_texts_are_exactly_the_students_translations(self):
        rows = build_translations.load_rows()
        keys = build_translations.build_keys(rows)
        files = {lang: read(f"{lang}.json") for lang in ("en", "ckb", "ms")}
        source = [r for r in rows if r["source"] == "dashboard_translations.json"]
        self.assertEqual(len(source), 485)
        for key, row in zip(keys, rows):
            for lang in ("en", "ckb", "ms"):
                self.assertEqual(files[lang][key], row[lang], f"{lang} {key}")   # copied, never changed

    def test_all_three_files_have_the_same_keys(self):
        en = set(read("en.json"))
        self.assertEqual(set(read("ckb.json")), en)
        self.assertEqual(set(read("ms.json")), en)

    def test_keys_are_short_and_readable(self):
        for key in read("en.json"):
            self.assertRegex(key, r"^[a-z]+\.[a-z0-9_]+$")
        self.assertEqual(read("en.json")["live.start_session"], "Start session")
        self.assertEqual(read("ckb.json")["live.start_session"], "دەستپێکردنی وانە")
        self.assertEqual(read("ms.json")["live.start_session"], "Mulakan sesi")

    def test_values_and_markers_are_kept_in_every_language(self):
        marker = re.compile(r"\{/?[a-z_]+\}")
        en, ckb, ms = read("en.json"), read("ckb.json"), read("ms.json")
        for key, text in en.items():
            want = sorted(marker.findall(text))
            self.assertEqual(sorted(marker.findall(ckb[key])), want, key)
            self.assertEqual(sorted(marker.findall(ms[key])), want, key)


class TestT(unittest.TestCase):
    def setUp(self):
        i18n.load(force=True)

    def test_three_languages(self):
        self.assertEqual(i18n.t("common.log_out"), "Log out")
        self.assertEqual(i18n.t("common.log_out", "ckb"), "چوونەدەرەوە")
        self.assertEqual(i18n.t("common.log_out", "ms"), "Log keluar")

    def test_values_are_filled(self):
        self.assertEqual(i18n.t("common.n_of_total", "en", n=17, total=24), "17 of 24")
        self.assertEqual(i18n.t("common.n_of_total", "ckb", n=17, total=24), "17 لە 24")
        self.assertEqual(i18n.t("common.n_of_total", "ms", n=17, total=24), "17 daripada 24")

    def test_markers_become_bold_link_and_code(self):
        text = i18n.t("live.session_stopped_press_start_session_to", "en")
        self.assertEqual(text, "Session stopped. Press <b>Start session</b> to begin.")
        link = i18n.t("live.students_must_be_informed_first_student", "ms", link="/evaluation/notice")
        self.assertIn('<a href="/evaluation/notice">notis pelajar</a>', link)
        self.assertIn("<code>results/real_class_check.md</code>",
                      i18n.t(i18n.key_for(read("en.json")[[k for k in read("en.json") if k.startswith("eval.during")][0]])))

    def test_values_are_made_safe_for_html(self):
        text = i18n.t("messages.suggestion_tip", "en", tip="<script>x</script>")
        self.assertNotIn("<script>", text)
        self.assertIn("&lt;script&gt;", text)

    def test_unknown_language_falls_back_to_english(self):
        self.assertEqual(i18n.t("common.log_out", "fr"), "Log out")
        self.assertEqual(i18n.normal_lang(None), "en")

    def test_missing_text_in_a_language_shows_english(self):
        texts = i18n.load()
        with mock.patch.dict(texts["ckb"], clear=False):
            del texts["ckb"]["common.log_out"]
            self.assertEqual(i18n.t("common.log_out", "ckb"), "Log out")

    def test_unknown_key_is_never_shown_as_a_key_name(self):
        with self.assertLogs("web.i18n", level="WARNING"):
            text = i18n.t("live.no_such_text")
        self.assertNotIn("live.", text)
        self.assertEqual(i18n.t("live.no_such_text_2", default="Start"), "Start")

    def test_plain_text_for_csv_and_json(self):
        self.assertEqual(i18n.plain("live.session_stopped_press_start_session_to", "ms"),
                         "Sesi dihentikan. Tekan Mulakan sesi untuk bermula.")

    def test_texts_the_code_has_in_english(self):
        self.assertEqual(i18n.translate_english("Ask the class a quick question.", "ms"),
                         "Tanya kelas satu soalan pantas.")
        self.assertEqual(i18n.translate_english("Not in the file at all.", "ckb"), "Not in the file at all.")

    def test_javascript_gets_every_key(self):
        texts = i18n.js_texts("ckb")
        self.assertEqual(set(texts), set(read("en.json")))
        self.assertEqual(texts["live.start_session"], "دەستپێکردنی وانە")

    def test_direction(self):
        self.assertEqual(i18n.text_dir("ckb"), "rtl")
        self.assertEqual(i18n.text_dir("ms"), "ltr")
        self.assertEqual(i18n.text_dir("en"), "ltr")
        self.assertEqual(i18n.LANGUAGES["ckb"]["name"], "کوردی")        # written in its own language


class TestInTheApp(unittest.TestCase):
    """The pages get t() and window.I18N in the language of the "lang" cookie (English by default)."""

    def setUp(self):
        import tempfile
        from app import app
        from core.demo import DemoEngine
        from database import db
        self.folder = tempfile.TemporaryDirectory()
        self.saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        self.app = app
        self.client = app.test_client()
        self.client.post("/login", data={"email": "teacher@smartclassroom.local",
                                         "password": "tpass4821", "role": "Teacher"})

    def tearDown(self):
        config.DATABASE_PATH = self.saved
        self.folder.cleanup()

    def i18n_on_page(self):
        page = self.client.get("/live").data.decode()
        start = page.index("window.I18N = ") + len("window.I18N = ")
        return json.loads(page[start:page.index(";\n", start)])

    def test_english_by_default(self):
        data = self.i18n_on_page()
        self.assertEqual((data["lang"], data["dir"]), ("en", "ltr"))
        self.assertEqual(data["texts"]["live.start_session"], "Start session")

    def test_lang_cookie_chooses_the_texts(self):
        self.client.set_cookie("lang", "ckb")
        data = self.i18n_on_page()
        self.assertEqual((data["lang"], data["dir"]), ("ckb", "rtl"))
        self.assertEqual(data["texts"]["live.start_session"], "دەستپێکردنی وانە")
        self.client.set_cookie("lang", "xx")                 # unknown -> English
        self.assertEqual(self.i18n_on_page()["lang"], "en")

    def test_t_in_templates(self):
        with self.app.test_request_context(headers={"Cookie": "lang=ms"}):
            self.app.preprocess_request()
            from flask import render_template_string
            self.assertEqual(render_template_string('{{ t("common.log_out") }}'), "Log keluar")


if __name__ == "__main__":
    unittest.main()
