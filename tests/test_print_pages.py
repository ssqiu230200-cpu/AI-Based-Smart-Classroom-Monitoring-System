# Tests for the languages Step 6: printed pages and the weekly report PDF in all 3 languages
#  - student notice, SUS form and weekly report (Export PDF = the browser's "Save as PDF")
#  - Kurdish: right-to-left + the Kurdish font; English / Malay: left-to-right, no extra font
# Run from the project folder:  python -m unittest tests.test_print_pages -v

import os
import tempfile
import unittest

import config
from app import app
from core.demo import DemoEngine
from web import i18n
from database import db

TEACHER = {"email": "teacher@smartclassroom.local", "password": "tpass4821", "role": "Teacher"}
PAGES = {"/evaluation/notice": "notice.notice_emotion_monitoring_in_this_class",
         "/evaluation/sus/print": "sus.smart_classroom_monitor_system_usability_scale",
         "/reports/weekly/print?week=2026-W44": "settings.weekly_report"}


class TestPrintPages(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        self.client = app.test_client()
        self.client.post("/login", data=TEACHER)

    def tearDown(self):
        config.DATABASE_PATH = self.saved
        self.folder.cleanup()

    def page(self, url, lang):
        db.set_language(db.get_user_by_email(TEACHER["email"])["id"], lang)
        return self.client.get(url).data.decode()

    def test_every_print_page_in_every_language(self):
        for url, key in PAGES.items():
            for lang in ("en", "ckb", "ms"):
                page = self.page(url, lang)
                rtl = lang == "ckb"
                self.assertIn(f'<html lang="{lang}" dir="{"rtl" if rtl else "ltr"}">', page, (url, lang))
                self.assertIn(str(i18n.t(key, lang)), page, (url, lang))
                self.assertEqual("fonts/fonts_arabic.css" in page, rtl, (url, lang))    # Kurdish font only for ckb (bundled, v1.0.1)

    def test_sus_questions_are_translated(self):
        page = self.page("/evaluation/sus/print", "ms")
        self.assertNotIn("I think that I would like to use this system frequently.", page)
        self.assertIn(i18n.translate("I think that I would like to use this system frequently.", "ms"), page)

    def test_week_number_keeps_its_order_in_kurdish(self):
        page = self.page("/reports/weekly/print?week=2026-W44", "ckb")
        self.assertIn('<bdi dir="ltr">2026-W44</bdi>', page)        # not shown as "W44-2026"


if __name__ == "__main__":
    unittest.main()
