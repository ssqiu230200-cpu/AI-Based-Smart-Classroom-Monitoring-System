# Tests for the languages Step 5: advice and the online AI in the teacher's language
#  - the AI instructions get the language line; the data sent is still numbers only (whitelist)
#  - an answer in the wrong language is refused -> the rule-based tips / code summary (translated) are used
#  - lesson summary: the teacher's account language; weekly sentence: the viewer's language
# Run from the project folder:  python -m unittest tests.test_ai_language -v

import json
import os
import tempfile
import time
import unittest
from unittest import mock

import config
from core import ai_assistant
from core.ai_prompts import summary_system_text, suggestions_system_text, weekly_system_text
from core.lesson_summary import WeeklySentences, build_week_numbers, make_summary, parse_sentence, parse_summary
from web import i18n
from database import db
from web.history import SessionSaver

READY = {"provider": "gemini", "ready": True}
NUMBERS = {"minute_of_lesson": 35, "lesson_length_min": 60, "time_of_day": "14:20", "students_detected": 24,
           "engagement_pct": 41, "low_share_pct": 33, "low_for_seconds": 45, "trend_last_5_min": "falling",
           "top_emotions": {"neutral": 45, "sad": 25, "happy": 15}, "alerts_this_lesson": 1, "tips_already_tried": []}
KURDISH = [{"tip_id": "quick_question", "action": "پرسیارێکی خێرا لە پۆلەکە بکە.", "why": "بەشداری 41%ە."},
           {"tip_id": "short_poll", "action": "ڕاپرسییەکی کورت بکە.", "why": "زۆربەی ڕووخسارەکان ئاسایین."},
           {"tip_id": "pair_work", "action": "با قوتابیان دوو بە دوو کار بکەن.", "why": "33% بەشدارییان نزمە."}]
ENGLISH = [{"tip_id": "quick_question", "action": "Ask a quick question.", "why": "Engagement is 41%."},
           {"tip_id": "short_poll", "action": "Run a short poll.", "why": "Most faces look neutral."},
           {"tip_id": "pair_work", "action": "Let students work in pairs.", "why": "33% show low engagement."}]


class TestInstructions(unittest.TestCase):
    def test_language_line_exactly_as_planned(self):
        tips = ai_assistant.TIPS
        for make in (lambda lang: suggestions_system_text(tips, lang), summary_system_text, weekly_system_text):
            self.assertIn("Answer in Central Kurdish (Sorani), Arabic script, simple words", make("ckb"))
            self.assertIn("Answer in Bahasa Melayu", make("ms"))
            self.assertIn("Simple English", make("en"))
            self.assertIn("JSON", make("ckb"))                       # the answer format stays the same
        self.assertEqual(suggestions_system_text(tips), ai_assistant.SYSTEM_TEXT)   # English unchanged

    def test_language_check(self):
        self.assertTrue(ai_assistant.in_language("پرسیارێکی خێرا بکە، 41%", "ckb"))
        self.assertFalse(ai_assistant.in_language("Ask a quick question.", "ckb"))
        self.assertTrue(ai_assistant.in_language("Tanya soalan pantas.", "ms"))
        self.assertFalse(ai_assistant.in_language("پرسیارێکی خێرا", "en"))


class TestSuggestions(unittest.TestCase):
    def ask(self, answer, lang):
        with mock.patch.object(ai_assistant, "ask_ai", return_value=json.dumps(answer)) as ask:
            result = ai_assistant.get_suggestions(NUMBERS, lang=lang)
        return result, ask

    def test_kurdish_answer_for_a_kurdish_teacher(self):
        result, ask = self.ask(KURDISH, "ckb")
        self.assertEqual(result, KURDISH)
        system_text, sent = ask.call_args[0]
        self.assertIn("Central Kurdish (Sorani)", system_text)
        self.assertEqual(json.loads(sent), NUMBERS)                   # still numbers only
        self.assertTrue(ai_assistant.check_whitelist(json.loads(sent)))

    def test_wrong_language_gives_the_rule_tips(self):
        result, _ = self.ask(ENGLISH, "ckb")
        self.assertIsNone(result)                                     # -> standard tips, translated on the page
        self.assertEqual(self.ask(ENGLISH, "ms")[0], ENGLISH)         # Malay uses Latin letters too

    def test_the_manager_passes_the_language(self):
        manager = ai_assistant.SuggestionManager(lambda event, data: None)
        manager.lang = "ckb"
        with mock.patch.object(ai_assistant, "get_suggestions", return_value=None) as ai:
            manager._ask_ai(1, NUMBERS, [], 0, True)
        self.assertEqual(ai.call_args.kwargs, {"lang": "ckb"})

    def test_rule_tips_are_translated(self):
        tip = ai_assistant.TIPS[0]["action"]
        self.assertNotEqual(i18n.translate(tip, "ckb"), tip)
        self.assertNotEqual(i18n.translate(tip, "ms"), tip)


class TestSummaryAndWeek(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = (config.DATABASE_PATH, config.AI_PROVIDER)
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        config.AI_PROVIDER = "off"                                    # tests never call the internet
        db.init_db()
        self.teacher = db.get_user_by_email(db.DEFAULT_ACCOUNTS[0]["email"])

    def tearDown(self):
        config.DATABASE_PATH, config.AI_PROVIDER = self.saved
        self.folder.cleanup()

    def lesson(self):
        saver, start = SessionSaver(), time.time() - 1200
        saver("session_started", {"started_at": start, "class_name": "x", "demo": False,
                                  "teacher_id": self.teacher["id"], "class_id": None})
        for second in range(0, 1200, 10):
            saver("record", {"record": {"time": start + second, "total": 10, "high": 5, "medium": 3, "low": 2,
                                        "engagement_pct": 65, "low_share_pct": 20,
                                        "emotion_counts": {"happy": 5, "neutral": 3, "sad": 2}}, "alert": None})
        saver("session_stopped", {"ended_at": start + 1200})
        return saver.session_id

    def test_summary_in_the_teachers_language(self):
        db.set_language(self.teacher["id"], "ckb")
        session_id = self.lesson()
        kurdish = json.dumps({"summary": "وانەیەکی ئارام بوو بە 65% بەشداری.", "idea": "پرسیارێکی خێرا زیاد بکە."})
        with mock.patch.object(ai_assistant, "provider_status", return_value=READY), \
                mock.patch.object(ai_assistant, "ask_ai", return_value=kurdish) as ask:
            self.assertEqual(make_summary(session_id, db)["source"], "ai")
        self.assertIn("Central Kurdish", ask.call_args[0][0])
        english = json.dumps({"summary": "A calm lesson at 65%.", "idea": "Add a quick question."})
        with mock.patch.object(ai_assistant, "provider_status", return_value=READY), \
                mock.patch.object(ai_assistant, "ask_ai", return_value=english):
            self.assertEqual(make_summary(session_id, db)["source"], "code")   # wrong language -> code version
        self.assertIsNone(parse_summary(english, "ckb"))

    def test_weekly_sentence_per_language(self):
        numbers = build_week_numbers([{"avg_engagement": 61, "started_at": time.time() - 3600}], 61, -4, 1, "neutral")
        sentences = WeeklySentences()
        answer = json.dumps({"sentence": "Minggu yang stabil pada 61%."})
        with mock.patch.object(ai_assistant, "provider_status", return_value=READY), \
                mock.patch.object(ai_assistant, "ask_ai", return_value=answer) as ask:
            self.assertIsNone(sentences.sentence(db, "2026-W44", 1, 2, numbers, "ms"))
            for _ in range(50):
                if db.get_weekly_sentence("2026-W44", 1, 2):
                    break
                time.sleep(0.05)
            self.assertIn("stabil", sentences.sentence(db, "2026-W44", 1, 2, numbers, "ms"))
            self.assertIn("Bahasa Melayu", ask.call_args[0][0])
            self.assertEqual(json.loads(ask.call_args[0][1]), numbers)           # numbers only
        # The Malay sentence is not shown to an English viewer (they get the code sentence)
        self.assertIsNone(sentences.sentence(db, "2026-W44", 1, 2, numbers, "en"))
        self.assertIsNone(parse_sentence(json.dumps({"sentence": "A steady week."}), "ckb"))


if __name__ == "__main__":
    unittest.main()
