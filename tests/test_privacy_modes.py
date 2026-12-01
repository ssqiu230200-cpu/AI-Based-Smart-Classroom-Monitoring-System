# Tests for the privacy update, Step A: the privacy texts ALWAYS explain both modes.
#  - Login (under the logo): Standard mode + Critical capture mode + "Current mode: {mode}"
#  - the full text on Settings & Help (privacy), the privacy page, the student notice, Evaluation & Ethics
#  - in English, Kurdish (right-to-left) and Malay, exactly as the student wrote them
#  - {mode}: admin switch off / on without a capturing lesson / on with a capturing lesson
# Run from the project folder:  python -m unittest tests.test_privacy_modes -v

import unittest
from unittest import mock

import config
from app import app
from core.demo import DemoEngine
from tests.test_capture_database import TEACHER, DatabaseTestCase
from web.security import login_limiter

# The student's texts (copied from the messages, without emojis - icons are drawn instead):
# login bullet 1, login bullet 2, full-text title, critical heading, last security line
TEXTS = {
    "en": ["No images stored by default — only numbers",
           "Optional lecturer review: encrypted face photos of critical moments, deleted within 7 days",
           "Privacy — this system has two modes.",
           "Critical capture mode (optional — only the admin can switch it on, only after the department has written "
           "consent from the students, and only for allowed classes; the lecturer chooses for each lesson)",
           "The system never recognises who a student is — no face recognition, no names."],
    "ckb": ["بە شێوەی بنەڕەتی هیچ وێنەیەک هەڵناگیرێت — تەنها ژمارە",
            "پێداچوونەوەی مامۆستا (هەڵبژاردەیی): وێنەی نهێنیکراوی ڕووخسار لە ساتە گرنگەکاندا، لە ماوەی 7 ڕۆژدا دەسڕدرێتەوە",
            "پاراستنی زانیاری — ئەم سیستەمە دوو دۆخی هەیە.",
            "دۆخی وێنەگرتنی هەستی گرنگ (هەڵبژاردەیی — تەنها بەڕێوەبەر دایدەگیرسێنێت، تەنها دوای ئەوەی بەشەکە ڕەزامەندیی "
            "نووسراوی قوتابیانی وەرگرت، و تەنها بۆ پۆلە ڕێگەپێدراوەکان؛ مامۆستا بۆ هەر وانەیەک بڕیار دەدات)",
            "سیستەمەکە هەرگیز ناناسێتەوە قوتابی کێیە — ناسینەوەی ڕووخسار نییە، ناو نییە."],
    "ms": ["Tiada imej disimpan secara lalai — hanya nombor",
           "Semakan pensyarah (pilihan): foto wajah disulitkan bagi saat kritikal, dipadam dalam 7 hari",
           "Privasi — sistem ini mempunyai dua mod.",
           "Mod tangkapan kritikal (pilihan — hanya pentadbir boleh menghidupkan, hanya selepas jabatan mendapat "
           "persetujuan bertulis daripada pelajar, dan hanya untuk kelas yang dibenarkan; pensyarah memilih bagi setiap kelas)",
           "Sistem tidak pernah mengenal pasti siapa pelajar — tiada pengecaman wajah, tiada nama."],
}
# "Current mode" in the full text: admin off / admin on, no lesson running / a lesson using it /
# a lesson running without it (the student's texts)
MODES = {"en": ("Current mode: Standard — no images", "Current mode: Lecturer review: available",
                "Current mode: Lecturer review: on", "Current mode: Standard — no images (this lesson)"),
         "ckb": ("دۆخی ئێستا: بنەڕەتی — بێ وێنە", "دۆخی ئێستا: پێداچوونەوەی مامۆستا: ئامادەیە",
                 "دۆخی ئێستا: پێداچوونەوەی مامۆستا: داگیرساوە", "دۆخی ئێستا: بنەڕەتی — بێ وێنە (ئەم وانەیە)"),
         "ms": ("Mod semasa: Standard — tiada imej", "Mod semasa: Semakan pensyarah: tersedia",
                "Mod semasa: Semakan pensyarah: hidup", "Mod semasa: Standard — tiada imej (kelas ini)")}
# The small line on the Login page: only switch off / on (never "this lesson")
LOGIN_MODE = {"en": ("Current mode: Standard — no images", "Current mode: Lecturer review on"),
              "ckb": ("دۆخی ئێستا: بنەڕەتی — بێ وێنە", "دۆخی ئێستا: پێداچوونەوەی مامۆستا داگیرساوە"),
              "ms": ("Mod semasa: Standard — tiada imej", "Mod semasa: Semakan pensyarah hidup")}
FULL_TEXT_PAGES = ("/settings", "/privacy", "/evaluation/notice", "/evaluation")


def visible(html):
    return html.split("window.I18N")[0]


class ModesTestCase(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        self.engine = DemoEngine(seed=0)
        app.config["ENGINE"] = self.engine
        app.config["TESTING"] = True
        login_limiter.failures.clear()

    def pages(self, lang):
        signed_in, anonymous = app.test_client(), app.test_client()
        for client in (signed_in, anonymous):
            client.set_cookie("lang", lang)
        signed_in.post("/login", data=TEACHER)
        result = {page: visible(signed_in.get(page).data.decode()) for page in FULL_TEXT_PAGES}
        result["/login"] = visible(anonymous.get("/login").data.decode())
        result["/privacy (signed out)"] = visible(anonymous.get("/privacy").data.decode())
        return result


class TestBothModesAlways(ModesTestCase):
    def check(self, mode_index):
        for lang, (line1, line2, title, critical, last) in TEXTS.items():
            pages = self.pages(lang)
            self.assertIn(line1, pages["/login"], lang)
            self.assertIn(line2, pages["/login"], lang)
            self.assertIn(LOGIN_MODE[lang][0 if mode_index == 0 else 1], pages["/login"], lang)
            self.assertNotIn(MODES[lang][3], pages["/login"], lang)                 # never "(this lesson)" on Login
            for emoji in ("🔒", "📷"):                                               # icons, no emojis
                self.assertNotIn(emoji, pages["/login"] + pages["/settings"], lang)
            for page in (*FULL_TEXT_PAGES, "/privacy (signed out)"):
                for text in (title, critical, last, MODES[lang][mode_index]):
                    self.assertIn(text, pages[page], f"{lang} {page}: {text[:30]}")
            self.assertIn('dir="rtl"' if lang == "ckb" else 'dir="ltr"', pages["/privacy (signed out)"])

    def test_admin_switch_off(self):
        self.check(0)

    @mock.patch.object(config, "CAPTURE_CRITICAL", True)
    def test_admin_switch_on_but_no_lesson_capturing(self):
        self.check(1)

    @mock.patch.object(config, "CAPTURE_CRITICAL", True)
    def test_admin_switch_on_and_a_lesson_capturing(self):
        self.engine.is_demo = False                          # like a real camera lesson
        self.engine.session_meta = {"teacher_id": None, "class_id": 1}     # class 1: allowed (the default)
        self.engine.running = True
        self.engine.capture_watcher.reset({"settings": {}, "priority": {}})
        try:
            self.check(2)
        finally:
            self.engine.running = False

    @mock.patch.object(config, "CAPTURE_CRITICAL", True)
    def test_admin_switch_on_and_a_lesson_without_it(self):
        self.engine.is_demo = False
        self.engine.session_meta = {"teacher_id": None, "class_id": 1}
        self.engine.running = True                           # the lecturer did not tick the lesson box
        self.engine.capture_watcher.reset(None)
        try:
            self.check(3)
        finally:
            self.engine.running = False


class TestPrivacyPage(ModesTestCase):
    def test_no_login_needed_and_no_photos(self):
        answer = app.test_client().get("/privacy")
        self.assertEqual(answer.status_code, 200)
        self.assertNotIn("/captures/", answer.data.decode())


if __name__ == "__main__":
    unittest.main()
