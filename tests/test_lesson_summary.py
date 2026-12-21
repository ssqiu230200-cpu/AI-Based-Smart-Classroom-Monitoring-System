# Tests for the final plan Step 4: lesson summary after Stop + weekly sentence
#  - works without the AI packages (summary made in code from the numbers)
#  - the AI gets numbers only (whitelist) and its answer is checked
# Run from the project folder:  python -m unittest discover tests -v

import json
import os
import tempfile
import time
import unittest
from unittest import mock

import config
from core import ai_assistant
from core.lesson_summary import (WeeklySentences, build_summary_numbers, build_week_numbers, check_summary_numbers,
                                 check_week_numbers, code_summary, make_summary, parse_summary)
from database import db
from web.history import SessionSaver, alerts_report
from web.reports import weekly_report

TIP = ai_assistant.TIPS[0]
READY = {"provider": "gemini", "ready": True}


def record(t, high, medium, low):
    total = high + medium + low
    return {"time": t, "total": total, "high": high, "medium": medium, "low": low,
            "engagement_pct": 100 * (high + 0.5 * medium) / total, "low_share_pct": 100 * low / total,
            "emotion_counts": {"happy": high, "neutral": medium, "sad": low}}


class SummaryTestCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = (config.DATABASE_PATH, config.AI_PROVIDER, config.LESSON_SUMMARY)
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        config.AI_PROVIDER = "off"                       # tests never call the internet
        db.init_db()
        self.teacher = db.get_user_by_email(db.DEFAULT_ACCOUNTS[0]["email"])
        self.class_id = db.list_classes(self.teacher["id"])[0]["id"]

    def tearDown(self):
        config.DATABASE_PATH, config.AI_PROVIDER, config.LESSON_SUMMARY = self.saved
        self.folder.cleanup()

    def lesson(self, start=None, dip=True, stop=True):
        """A 30-minute lesson (one record every 10 s): engagement drops in minutes 18-24 if dip."""
        saver = SessionSaver()
        start = start or time.time() - 1800
        saver("session_started", {"started_at": start, "class_name": "CSC584 · Secret name", "demo": False,
                                  "teacher_id": self.teacher["id"], "class_id": self.class_id})
        for second in range(0, 1800, 10):
            low = 9 if dip and 18 * 60 <= second < 24 * 60 else 2
            saver("record", {"record": record(start + second, 12, 8, low), "alert": None})
        if dip:
            saver("alert_resolved", {"number": 1, "started_at": start + 1080, "fired_at": start + 1140,
                                     "ended_at": start + 1440, "peak_low_pct": 31, "peak_at": start + 1200,
                                     "not_participating": 9, "total": 29, "main_emotion": "sad"})
        if stop:
            saver("session_stopped", {"ended_at": start + 1800})
        return saver.session_id, start


class TestSummaryNumbers(SummaryTestCase):
    def test_numbers_pass_the_whitelist_and_contain_no_names(self):
        session_id, _ = self.lesson()
        numbers = build_summary_numbers(db.get_summary(session_id), db.get_minutes(session_id),
                                        db.get_tip_feedback(session_id))
        self.assertTrue(check_summary_numbers(numbers))
        sent = json.dumps(numbers)
        for private in ("Secret", "CSC584", self.teacher["name"], self.teacher["email"]):
            self.assertNotIn(private, sent)
        self.assertEqual(numbers["lesson_minutes"], 30)
        self.assertEqual(numbers["alerts"], 1)
        self.assertTrue(18 <= numbers["lowest_minute"] <= 23)            # when it dropped

    def test_whitelist_refuses_anything_extra(self):
        session_id, _ = self.lesson()
        numbers = build_summary_numbers(db.get_summary(session_id), db.get_minutes(session_id), [])
        self.assertFalse(check_summary_numbers({**numbers, "class_name": "CSC584"}))
        self.assertFalse(check_summary_numbers({**numbers, "tips_tried": [{"tip": "Ask Ali", "result": "helped"}]}))
        self.assertFalse(check_summary_numbers({**numbers, "part_of_day": "Ali's class"}))

    def test_tip_result_helped_or_not(self):
        session_id, start = self.lesson(stop=False)
        db.add_tip_feedback(session_id, {"alert_number": 1, "tip_id": TIP["id"], "verdict": "tried", "source": "standard",
                                         "time": start + 1200, "reaction_seconds": 60, "engagement_before": 45,
                                         "low_share_before": 31})
        db.add_tip_result(session_id, {"tip_id": TIP["id"], "time": start + 1200, "engagement_after": 58,
                                       "low_share_after": 10})
        numbers = build_summary_numbers({"started_at": start, "duration_minutes": 30, "avg_students": 22,
                                         "avg_engagement": 60, "emotion_totals": "{}", "alerts_count": 1,
                                         "longest_low_period": 360}, db.get_minutes(session_id),
                                        db.get_tip_feedback(session_id))
        self.assertEqual(numbers["tips_tried"], [{"tip": TIP["action"][:60], "result": "helped"}])
        self.assertTrue(check_summary_numbers(numbers))
        self.assertIn(TIP["action"][:60], code_summary(numbers)["summary"])     # "... helped"


class TestCodeSummary(SummaryTestCase):
    def numbers(self, **changes):
        base = {"lesson_minutes": 50, "part_of_day": "morning", "avg_students": 24, "avg_engagement_pct": 58,
                "start_engagement_pct": 62, "end_engagement_pct": 55, "lowest_minute": 31,
                "lowest_engagement_pct": 41, "alerts": 2, "longest_low_seconds": 130,
                "top_emotions": {"neutral": 40, "happy": 30, "sad": 20}, "tips_tried": []}
        return {**base, **changes}

    def test_two_or_three_sentences_and_one_idea(self):
        result = code_summary(self.numbers())
        self.assertIn("58%", result["summary"])
        self.assertIn("minute 31", result["summary"])
        self.assertIn("2 low-engagement alerts", result["summary"])
        self.assertIn(result["summary"].count("."), (2, 3))
        self.assertIn("minute 26", result["idea"])                        # plan something before the drop

    def test_good_lesson(self):
        result = code_summary(self.numbers(alerts=0, avg_engagement_pct=72, start_engagement_pct=70,
                                           end_engagement_pct=73))
        self.assertIn("steady", result["summary"])
        self.assertIn("worked well", result["idea"])


class TestAfterStop(SummaryTestCase):
    def test_summary_saved_after_stop_without_ai(self):
        session_id, _ = self.lesson()                     # AI_PROVIDER = "off" (like no google-genai)
        saved = db.get_lesson_summary(session_id)
        self.assertEqual(saved["source"], "code")
        self.assertIn("30-minute", saved["summary"])
        report = alerts_report(session_id, threshold=25)
        self.assertEqual(report["lesson_summary"]["idea"], saved["idea"])

    def test_switched_off(self):
        config.LESSON_SUMMARY = False
        session_id, _ = self.lesson()
        self.assertIsNone(db.get_lesson_summary(session_id))

    def test_ai_answer_replaces_the_code_summary(self):
        session_id, _ = self.lesson()
        answer = json.dumps({"summary": "A calm lesson at 60% with one dip near minute 20.",
                             "idea": "Add a pair task around minute 15."})
        with mock.patch.object(ai_assistant, "provider_status", return_value=READY), \
                mock.patch.object(ai_assistant, "ask_ai", return_value=answer) as ask:
            result = make_summary(session_id, db)
        self.assertEqual(result["source"], "ai")
        self.assertEqual(db.get_lesson_summary(session_id)["source"], "ai")
        sent = json.loads(ask.call_args[0][1])                            # what went to the AI
        self.assertTrue(check_summary_numbers(sent))

    def test_bad_ai_answer_keeps_the_code_summary(self):
        session_id, _ = self.lesson()
        for answer in (None, "not json", json.dumps({"summary": "word " * 200, "idea": "x"}), "[1, 2]"):
            with mock.patch.object(ai_assistant, "provider_status", return_value=READY), \
                    mock.patch.object(ai_assistant, "ask_ai", return_value=answer):
                self.assertEqual(make_summary(session_id, db)["source"], "code")
        self.assertIsNone(parse_summary('{"summary": "ok"}'))             # idea missing


class TestWeeklySentence(SummaryTestCase):
    def week_numbers(self):
        lessons = [{"avg_engagement": 61, "started_at": time.time() - 3600}]
        return build_week_numbers(lessons, 61, -4, 1, "neutral")

    def test_week_numbers_whitelist(self):
        numbers = self.week_numbers()
        self.assertTrue(check_week_numbers(numbers))
        self.assertFalse(check_week_numbers({**numbers, "teacher": "Aisha"}))
        self.assertFalse(check_week_numbers({**numbers, "change_vs_last_week": 500}))

    def test_code_sentence_when_ai_is_off(self):
        self.lesson(start=time.time() - 1900)
        rows = weekly_report()["rows"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["sentence_source"], "code")
        self.assertTrue(rows[0]["sentence"])

    def test_ai_sentence_is_fetched_once_and_saved(self):
        sentences = WeeklySentences()
        numbers = self.week_numbers()
        answer = json.dumps({"sentence": "A steady week at 61%; Thursday afternoon was a little lower."})
        with mock.patch.object(ai_assistant, "provider_status", return_value=READY), \
                mock.patch.object(ai_assistant, "ask_ai", return_value=answer) as ask:
            self.assertIsNone(sentences.sentence(db, "2026-W44", 1, 2, numbers))   # first time: code sentence
            for _ in range(50):                                               # background thread
                if db.get_weekly_sentence("2026-W44", 1, 2):
                    break
                time.sleep(0.05)
            self.assertIn("steady week", sentences.sentence(db, "2026-W44", 1, 2, numbers))
            self.assertEqual(ask.call_count, 1)
        # New lessons change the numbers -> the saved sentence is not used any more
        self.assertIsNone(sentences.sentence(db, "2026-W44", 1, 2, {**numbers, "lessons": 2}))


if __name__ == "__main__":
    unittest.main()
