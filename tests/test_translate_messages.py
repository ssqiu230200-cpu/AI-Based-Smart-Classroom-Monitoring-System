# Tests for the languages Step 4: every page and message in the teacher's language
#  - messages the Python code makes in English are translated before they are shown (web/i18n.py translate)
#  - /api/ answers, error pages and CSV files follow the chosen language
# Run from the project folder:  python -m unittest tests.test_translate_messages -v

import os
import tempfile
import unittest

import config
from app import app
from core.demo import DemoEngine
from web import i18n
from database import db

TEACHER = {"email": "teacher@smartclassroom.local", "password": "tpass4821", "role": "Teacher"}


class TestTranslate(unittest.TestCase):
    def test_numbers_are_put_back(self):
        self.assertEqual(i18n.translate("Engagement 38% ▼", "ms"), "Penglibatan 38% ▼")
        self.assertEqual(i18n.translate("3 min later: 40% → 41%", "ms"), "3 minit kemudian: 40% → 41%")
        self.assertIn("38", i18n.translate("Engagement 38% ▼", "ckb"))

    def test_text_values_are_translated_too(self):
        # {tip} and {emotion} inside a sentence
        self.assertEqual(i18n.translate("Most faces look sad (40%) and class engagement is 50%.", "ms"),
                         "Kebanyakan wajah kelihatan sedih (40%) dan penglibatan kelas ialah 50%.")
        self.assertEqual(i18n.translate("Signs of fatigue: engagement has been falling for about 10 minutes "
                                        "(70% → 55%).", "ms"),
                         "Tanda-tanda keletihan: penglibatan menurun selama kira-kira 10 minit (70% → 55%).")

    def test_the_students_own_sentence_is_used(self):
        # the lesson summary sentence from dashboard_translations.json (two sentences in one)
        english = ("This 45-minute morning lesson had an average engagement of 61%. Engagement was lowest around "
                   "minute 31 (38%), and there were 2 low-engagement alerts.")
        self.assertTrue(i18n.translate(english, "ms").startswith("Kuliah pagi selama 45 minit ini"))

    def test_bold_marker_and_value_b(self):
        # {b} without {/b} is a value ("{a}% → {b}%"), {b}..{/b} is bold
        self.assertEqual(i18n.plain("messages.3_min_later_a", "en", a=40, b=41), "3 min later: 40% → 41%")
        self.assertIn("<b>", str(i18n.t("live.session_stopped_press_start_session_to", "en")))

    def test_dates_and_unknown_text(self):
        self.assertEqual(i18n.translate("21 Oct 2026 · 09:02-09:50 · 3 alerts", "ms"), "21 Okt 2026 · 09:02-09:50 · 3 amaran")
        self.assertEqual(i18n.translate("Demo Teacher", "ckb"), "Demo Teacher")       # names stay as written
        self.assertEqual(i18n.translate("Engagement 38%", "en"), "Engagement 38%")    # English unchanged

    def test_page_title_and_glow(self):
        self.assertEqual(str(i18n.title_html("LIVE MONITOR DASHBOARD")), "<b>LIVE MONITOR</b> DASHBOARD")
        self.assertEqual(str(i18n.title_html("SETTINGS & HELP")), "<b>SETTINGS</b> &amp; HELP")
        # t() already gives safe HTML: the "&" must not be escaped twice (the page showed "&amp;")
        self.assertEqual(str(i18n.title_html(i18n.t("settings.settings_help", "en"))), "<b>SETTINGS</b> &amp; HELP")
        self.assertEqual(str(i18n.title_html(i18n.t("settings.settings_help", "ms"))), "<b>TETAPAN</b> &amp; BANTUAN")
        self.assertIn('as it <span class="holo-text">happens.</span>',          # Job 5: the last word in gold
                      str(i18n.glow_html("See how your class is engaging, as it happens.")))


class TestPages(unittest.TestCase):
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

    def sign_in(self, lang):
        self.client.post("/language", data={"lang": lang})
        self.client.post("/login", data=TEACHER)

    def test_pages_have_no_english_buttons(self):
        self.sign_in("ms")
        page = self.client.get("/live").data.decode()
        self.assertIn("Mulakan sesi", page)
        self.assertNotIn(">Start session<", page)
        self.assertIn("<b>PAPAN PEMUKA PEMANTAUAN</b> LANGSUNG", page)

    def test_api_messages_are_translated(self):
        self.sign_in("ms")
        answer = self.client.post("/api/coach/ask", headers={"X-Requested-With": "fetch"}).get_json()
        self.assertEqual(answer["message"], "Mulakan sesi dahulu.")          # "Start a session first."

    def test_error_page_in_the_chosen_language(self):
        self.sign_in("ckb")
        response = self.client.get("/no-such-page")
        self.assertEqual(response.status_code, 404)
        self.assertIn(i18n.plain("common.page_not_found", "ckb"), response.data.decode())
        self.assertIn('dir="rtl"', response.data.decode())

    def test_csv_header_in_the_chosen_language(self):
        self.sign_in("ms")
        csv = self.client.get("/reports/weekly.csv").data.decode("utf-8")
        self.assertTrue(csv.startswith("﻿"))                           # Excel reads the letters correctly
        self.assertIn("Jumlah minit", csv)


if __name__ == "__main__":
    unittest.main()
