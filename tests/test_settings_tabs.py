# Tests for the Settings & Help design (fix step 2): tabs for every account.
#  - 5 tabs: General · Teaching mode · Camera · Privacy & data · Help (English, Kurdish, Malay - the student's words)
#  - every tab has at most 2 columns (a tab with one card is centred by the CSS)
#  - Privacy & data: LEFT the short privacy card (2 short lines, "Students were informed", notice links, cookies,
#    "Privacy details" pop-up with the full text), RIGHT the critical emotion capture card
#  - the old long switch "Only short face photos of critical moments are kept..." is gone
#  - teachers: both cards, but no admin switch; the last open tab is remembered (settings.js)
# Run from the project folder:  python -m unittest tests.test_settings_tabs -v

import os
import re
import unittest
from unittest import mock

import config
from app import app
from core.demo import DemoEngine
from tests.test_capture_database import HEAD, TEACHER, DatabaseTestCase
from web.security import login_limiter

TABS = {"en": ["General", "Teaching mode", "Camera", "Privacy &amp; data", "Help"],
        "ckb": ["گشتی", "دۆخی وانەوتنەوە", "کامێرا", "پاراستن و داتا", "یارمەتی"],
        "ms": ["Umum", "Mod mengajar", "Kamera", "Privasi &amp; data", "Bantuan"]}
SHORT_LINES = {"en": ["No images stored by default — only numbers",
                      "Optional lecturer review: encrypted photos, deleted within 7 days"],
               "ckb": ["بە شێوەی بنەڕەتی هیچ وێنەیەک هەڵناگیرێت — تەنها ژمارە",
                       "پێداچوونەوەی مامۆستا (هەڵبژاردەیی): وێنەی نهێنیکراو، لە ماوەی 7 ڕۆژدا دەسڕدرێتەوە"],
               "ms": ["Tiada imej disimpan secara lalai — hanya nombor",
                      "Semakan pensyarah (pilihan): foto disulitkan, dipadam dalam 7 hari"]}
OLD_SWITCH = "Only short face photos of critical moments are kept"


def visible(html):
    return html.split("window.I18N")[0]


def panels(page):
    """{tab name: html of that tab}"""
    parts = re.split(r'data-tab-panel="(\w+)"', page)
    return {parts[i]: parts[i + 1].split("</section>")[0] for i in range(1, len(parts), 2)}


class TabsTestCase(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        login_limiter.failures.clear()

    def settings(self, account=TEACHER, lang="en"):
        client = app.test_client()
        client.set_cookie("lang", lang)
        client.post("/login", data=account)
        return visible(client.get("/settings").data.decode())


class TestTabs(TabsTestCase):
    def test_five_tabs_in_every_language(self):
        for lang, names in TABS.items():
            page = self.settings(lang=lang)
            buttons = re.findall(r'role="tab"[^>]*>([^<]+)</button>', page)
            self.assertEqual(buttons, names, lang)
            self.assertEqual(list(panels(page)), ["general", "teaching", "camera", "privacy", "help"], lang)

    @mock.patch.object(config, "CAPTURE_CRITICAL", True)
    def test_at_most_two_columns_per_tab(self):
        for account in (TEACHER, HEAD):
            for name, html in panels(self.settings(account)).items():
                self.assertLessEqual(html.count('class="settings-column"'), 2, f"{account['email']} {name}")

    def test_the_last_tab_is_remembered(self):
        with open(os.path.join(config.BASE_DIR, "web", "static", "js", "settings.js"), encoding="utf-8") as file:
            script = file.read()
        self.assertIn("localStorage.setItem(TAB_KEY", script)
        self.assertIn("localStorage.getItem(TAB_KEY", script)


class TestPrivacyAndData(TabsTestCase):
    def test_short_privacy_card_in_every_language(self):
        for lang, lines in SHORT_LINES.items():
            privacy = panels(self.settings(lang=lang))["privacy"]
            for line in lines:
                self.assertIn(line, privacy, lang)
            for part in ('id="students-informed"', "/evaluation/notice", "data-privacy-details"):
                self.assertIn(part, privacy, f"{lang} {part}")

    def test_full_text_in_the_pop_up(self):
        page = self.settings()
        dialog = page.split('id="privacy-dialog"')[1].split("</dialog>")[0]
        self.assertIn("Privacy — this system has two modes.", dialog)
        self.assertIn("Current mode:", dialog)
        self.assertNotIn("Privacy — this system has two modes.", page.split('id="privacy-dialog"')[0])

    @mock.patch.object(config, "CAPTURE_CRITICAL", True)
    def test_admin_privacy_left_capture_right_and_no_old_switch(self):
        page = self.settings(HEAD)
        privacy = panels(page)["privacy"]
        self.assertEqual(privacy.count('class="settings-column"'), 2)
        self.assertLess(privacy.index('id="privacy"'), privacy.index('id="capture-card"'))
        self.assertIn('id="capture-switch"', privacy)
        self.assertNotIn(OLD_SWITCH, page)
        self.assertNotIn("<details open", privacy)                    # capture sections closed by default

    @mock.patch.object(config, "CAPTURE_CRITICAL", True)
    def test_teacher_sees_both_cards_without_the_switch(self):
        privacy = panels(self.settings(TEACHER))["privacy"]
        self.assertEqual(privacy.count('class="settings-column"'), 2)
        self.assertIn('id="capture-card"', privacy)
        self.assertNotIn('id="capture-switch"', privacy)

    def test_teacher_with_capture_off_one_centred_card(self):
        with mock.patch.object(config, "CAPTURE_CRITICAL", False):
            privacy = panels(self.settings(TEACHER))["privacy"]
        self.assertEqual(privacy.count('class="settings-column"'), 1)
        self.assertNotIn('id="capture-card"', privacy)


if __name__ == "__main__":
    unittest.main()
