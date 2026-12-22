# Tests for Step 8 of "Critical emotion capture": the texts in three languages.
#  - the student's own translations are used EXACTLY as written (copied from the student's message)
#  - every text of the feature exists in English, Kurdish and Malay, and is really translated
#  - the list for the native-speaker check (results/capture_translations.md) can be made
# Run from the project folder:  python -m unittest tests.test_capture_texts -v

import json
import os
import unittest

import config
from app import app
from tests.test_capture_database import HEAD
from tests.test_capture_review import ReviewTestCase
from tools.translations import list_capture_texts

# English | Kurdish (Sorani) | Malay - exactly as the student wrote them
GIVEN = [
    ("Critical emotion capture", "وێنەگرتنی هەستی گرنگ", "Tangkapan emosi kritikal"),
    ("Critical", "گرنگ", "Kritikal"),
    ("Normal", "ئاسایی", "Biasa"),
    ("Review captures", "پێداچوونەوەی وێنەکان", "Semak tangkapan"),
    ("{n} to review", "{n} بۆ پێداچوونەوە", "{n} untuk disemak"),
    ("Yes, correct", "بەڵێ، ڕاستە", "Ya, betul"),
    ("No, wrong", "نەخێر، هەڵەیە", "Tidak, salah"),
    ("Delete now", "ئێستا بیسڕەوە", "Padam sekarang"),
    ("Deleted in {n} days", "لە {n} ڕۆژی تردا دەسڕدرێتەوە", "Dipadam dalam {n} hari"),
    ("Pending", "چاوەڕوان", "Menunggu"),
    ("Accepted", "پەسەندکراو", "Diterima"),
    ("Rejected", "ڕەتکراوە", "Ditolak"),
    ("Expired", "بەسەرچوو", "Tamat tempoh"),
    ("Accepted cases (last 7 days)", "حاڵەتە پەسەندکراوەکان (7 ڕۆژی ڕابردوو)", "Kes diterima (7 hari lepas)"),
    ("Lecturer-confirmed precision", "وردی پشتڕاستکراو لەلایەن مامۆستاوە", "Ketepatan disahkan pensyarah"),
    ("For student support and feedback only — not for marks or discipline.",
     "تەنها بۆ پشتگیری و فیدباکی قوتابی — نەک بۆ نمرە یان سزا.",
     "Untuk sokongan dan maklum balas pelajar sahaja — bukan untuk markah atau tindakan disiplin."),
    ("Photos of critical moments are kept for lecturer review for up to 7 days, then deleted.",
     "وێنەی ساتە گرنگەکان بۆ پێداچوونەوەی مامۆستا تا 7 ڕۆژ هەڵدەگیرێن، پاشان دەسڕدرێنەوە.",
     "Foto saat kritikal disimpan untuk semakan pensyarah sehingga 7 hari, kemudian dipadam."),
    ("Only short face photos of critical moments are kept, encrypted, for lecturer review, and deleted after 7 days "
     "at the latest. Rejected photos are deleted at once. The system never recognises who a student is.",
     "تەنها وێنەی کورتی ڕووخسار لە ساتە گرنگەکاندا، بە نهێنیکراوی، بۆ پێداچوونەوەی مامۆستا هەڵدەگیرێت، و لە ماوەی "
     "7 ڕۆژدا دەسڕدرێتەوە. وێنە ڕەتکراوەکان یەکسەر دەسڕدرێنەوە. سیستەمەکە هەرگیز ناناسێتەوە قوتابی کێیە.",
     "Hanya foto wajah ringkas bagi saat kritikal disimpan, disulitkan, untuk semakan pensyarah, dan dipadam "
     "selewat-lewatnya selepas 7 hari. Foto yang ditolak dipadam serta-merta. Sistem tidak pernah mengenal pasti siapa pelajar."),
]


def language(code):
    with open(os.path.join(config.BASE_DIR, "translations", f"{code}.json"), encoding="utf-8") as f:
        return json.load(f)


class TestGivenTexts(unittest.TestCase):
    def test_used_exactly_as_written(self):
        en, ckb, ms = language("en"), language("ckb"), language("ms")
        for english, kurdish, malay in GIVEN:
            keys = [key for key, text in en.items() if text == english and key.split(".")[0] in ("capture", "notice")]
            self.assertTrue(keys, english)
            for key in keys:
                self.assertEqual(ckb[key], kurdish, key)
                self.assertEqual(ms[key], malay, key)


class TestAllTexts(unittest.TestCase):
    def test_every_capture_text_in_three_languages(self):
        rows = list_capture_texts.capture_rows()
        self.assertGreaterEqual(len(rows), 80)
        en, ckb, ms = language("en"), language("ckb"), language("ms")
        for row in rows:
            key = f"{row['page']}.{row['key']}"
            self.assertIn(key, en)
            for lang, texts in (("ckb", ckb), ("ms", ms)):
                self.assertTrue(texts.get(key, "").strip(), f"{lang} {key}")
            self.assertNotEqual(ckb[key], en[key], key)               # Kurdish is really translated

    def test_list_for_the_native_speaker_check(self):
        list_capture_texts.main()
        with open(list_capture_texts.OUTPUT, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("| given |", text)
        self.assertIn("| translated |", text)
        self.assertIn("وێنەگرتنی هەستی گرنگ", text)


class TestPagesInThreeLanguages(ReviewTestCase):
    """The new pages really show the texts in each language (Kurdish right-to-left)."""

    def test_review_page_and_settings_card(self):
        expected = {"en": ("Review captures", "Yes, correct", "Critical emotion capture", 'dir="ltr"'),
                    "ckb": ("پێداچوونەوەی وێنەکان", "بەڵێ، ڕاستە", "وێنەگرتنی هەستی گرنگ", 'dir="rtl"'),
                    "ms": ("Semak tangkapan", "Ya, betul", "Tangkapan emosi kritikal", 'dir="ltr"')}
        for lang, (title, yes, card, direction) in expected.items():
            client = app.test_client()
            client.set_cookie("lang", lang)
            client.post("/login", data=HEAD)
            client.post("/review", data={"password": HEAD["password"]})
            review = client.get("/review").data.decode().split("window.I18N")[0]
            settings = client.get("/settings").data.decode().split("window.I18N")[0]
            self.assertIn(title, review, lang)
            self.assertNotIn(yes, review, lang)       # Job 1: head of department sees counts only, no Yes/No
            self.assertIn(direction, review, lang)
            self.assertIn(card, settings, lang)


if __name__ == "__main__":
    unittest.main()
