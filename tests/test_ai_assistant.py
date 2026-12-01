# Tests for core/ai_assistant.py - the online AI layer (no real API calls are made here)
# Run from the project folder:  python -m unittest discover tests -v

import json
import os
import time
import unittest
from unittest import mock

import config
from core import ai_assistant
from core.ai_assistant import (ALLOWED_FIELDS, SuggestionManager, SuggestionTimer, build_lesson_numbers,
                               check_whitelist, get_suggestions, parse_suggestions, provider_status,
                               standard_suggestions)

GOOD_ANSWER = json.dumps([
    {"tip_id": "quick_question", "action": "Ask a quick question to the class.",
     "why": "Engagement has been falling for 5 minutes."},
    {"tip_id": "stretch_break", "action": "Give a 2-minute stretch break.",
     "why": "It is minute 35 of a long afternoon lesson."},
    {"tip_id": "pair_work", "action": "Switch to pair work.", "why": "Many students look neutral or sad."},
])
# A complete, allowed set of class numbers (the example from the project prompt)
NUMBERS = {"minute_of_lesson": 35, "lesson_length_min": 60, "time_of_day": "14:20",
           "students_detected": 18, "engagement_pct": 42, "low_share_pct": 39,
           "low_for_seconds": 150, "trend_last_5_min": "falling",
           "top_emotions": {"neutral": 45, "sad": 25, "happy": 15},
           "alerts_this_lesson": 2, "tips_already_tried": ["quick question"]}


def ready_provider(answer_function):
    """Pretend the package is installed and the key is set, and replace the real API call."""
    return [mock.patch.object(ai_assistant, "_module_found", return_value=True),
            mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test-key-123"}),
            mock.patch.object(config, "AI_PROVIDER", "gemini"),
            mock.patch.dict(ai_assistant.ASK, {"gemini": answer_function})]


class TestAiAssistant(unittest.TestCase):
    def run_with(self, answer_function, numbers=NUMBERS):
        patches = ready_provider(answer_function)
        for p in patches:
            p.start()
        try:
            return get_suggestions(numbers)
        finally:
            for p in reversed(patches):
                p.stop()

    def test_good_answer_gives_3_suggestions(self):
        suggestions = self.run_with(lambda system, user: GOOD_ANSWER)
        self.assertEqual(len(suggestions), 3)
        self.assertEqual(suggestions[0]["action"], "Ask a quick question to the class.")
        self.assertEqual(suggestions[0]["tip_id"], "quick_question")

    def test_ai_off_means_rule_based(self):
        with mock.patch.object(config, "AI_PROVIDER", "off"):
            self.assertIsNone(get_suggestions(NUMBERS))
            self.assertFalse(provider_status()["ready"])

    def test_missing_package_or_key_means_rule_based(self):
        with mock.patch.object(config, "AI_PROVIDER", "gemini"), \
                mock.patch.object(ai_assistant, "_module_found", return_value=False):
            self.assertIsNone(get_suggestions(NUMBERS))
        with mock.patch.object(config, "AI_PROVIDER", "gemini"), \
                mock.patch.object(ai_assistant, "_module_found", return_value=True), \
                mock.patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            self.assertEqual(provider_status()["reason"], "GEMINI_API_KEY is empty in .env.")

    def test_error_means_rule_based(self):
        def broken(system, user):
            raise ConnectionError("no internet")
        self.assertIsNone(self.run_with(broken))

    def test_slow_api_does_not_freeze(self):
        def slow(system, user):
            time.sleep(30)
            return GOOD_ANSWER
        start = time.time()
        with mock.patch.object(config, "AI_TIMEOUT_SECONDS", 1):
            self.assertIsNone(self.run_with(slow))
        self.assertLess(time.time() - start, 3)                    # gave up after the timeout

    def test_wrong_answers_are_refused(self):
        good = json.loads(GOOD_ANSWER)
        not_in_list = [{**good[0], "tip_id": "made_up_tip"}] + good[1:]
        twice = [good[0], good[0], good[1]]
        too_long = [{**good[0], "action": "word " * 30}] + good[1:]
        for answer in ["not json", "{}", json.dumps(good[:1]), json.dumps(not_in_list), json.dumps(twice),
                       json.dumps([{**g, "why": ""} for g in good]), json.dumps(too_long)]:
            self.assertIsNone(parse_suggestions(answer), answer)
        # A tip the teacher already tried must not come back
        self.assertIsNone(parse_suggestions(GOOD_ANSWER, tried=["pair_work"]))
        self.assertEqual(len(parse_suggestions(GOOD_ANSWER)), 3)

    def test_ai_must_choose_from_the_tip_list(self):
        self.assertIn("quick_question", ai_assistant.SYSTEM_TEXT)       # the list is in the instructions
        self.assertGreaterEqual(len(ai_assistant.TIPS), 15)
        for tip in ai_assistant.TIPS:
            self.assertLessEqual(len(tip["action"].split()), 12, tip["id"])

    def test_status_never_shows_the_key(self):
        with mock.patch.object(config, "AI_PROVIDER", "gemini"), \
                mock.patch.dict(os.environ, {"GEMINI_API_KEY": "secret-key-xyz"}):
            self.assertNotIn("secret-key-xyz", json.dumps(provider_status()))

    def test_sent_text_is_the_numbers_only(self):
        sent = {}

        def capture(system, user):
            sent["user"] = user
            return GOOD_ANSWER
        self.run_with(capture)
        self.assertEqual(json.loads(sent["user"]), NUMBERS)


class TestWhitelist(unittest.TestCase):
    """Only the 11 allowed class numbers may ever be sent to the AI."""

    def lesson(self):
        """3 minutes of a lesson: per-second records like the engine makes them, plus extra
        fields (an ID, a name, a picture) that must NEVER be copied into the AI data."""
        start = 1_000_000.0
        timeline = []
        for second in range(400):
            sad = 2 if second < 200 else 8                          # more sad faces after 200 s
            timeline.append({"time": start + second, "total": 20, "high": 10, "medium": 10 - sad, "low": sad,
                             "engagement_pct": 100 * (10 + 0.5 * (10 - sad)) / 20, "low_share_pct": 100 * sad / 20,
                             "emotion_counts": {"happy": 10, "neutral": 10 - sad, "sad": sad},
                             "student_ids": ["S01", "S02"], "teacher": "Ms Example", "jpeg": b"\xff\xd8"})
        alert = mock.Mock(started_at=start + 330, ended_at=None)
        return build_lesson_numbers(timeline, start, start + 399, [alert], tips_tried=["quick question"])

    def test_built_data_has_exactly_the_allowed_fields(self):
        data = self.lesson()
        self.assertEqual(set(data), set(ALLOWED_FIELDS))
        self.assertTrue(check_whitelist(data))
        text = json.dumps(data)
        for forbidden in ["S01", "Ms Example", "student_ids", "teacher", "jpeg"]:
            self.assertNotIn(forbidden, text)

    def test_built_numbers_are_right(self):
        data = self.lesson()
        self.assertEqual(data["minute_of_lesson"], 6)              # 399 s after the start
        self.assertEqual(data["students_detected"], 20)
        self.assertEqual(data["low_share_pct"], 40)
        self.assertEqual(data["low_for_seconds"], 69)
        self.assertEqual(data["trend_last_5_min"], "falling")      # more sad faces than 5 minutes ago
        self.assertEqual(data["top_emotions"], {"happy": 50, "sad": 40, "neutral": 10})
        self.assertEqual(data["alerts_this_lesson"], 1)

    def test_anything_extra_is_never_sent(self):
        calls = []

        def capture(system, user):
            calls.append(user)
            return GOOD_ANSWER
        patches = ready_provider(capture)
        for p in patches:
            p.start()
        try:
            for extra in [{"teacher_name": "Ms Example"}, {"class_name": "CSC584"}, {"email": "a@b.edu"},
                          {"student_ids": ["S01"]}, {"image": "base64..."}]:
                self.assertIsNone(get_suggestions({**NUMBERS, **extra}), extra)
            self.assertIsNone(get_suggestions({**NUMBERS, "top_emotions": {"Ms Example": 50}}))
            self.assertIsNone(get_suggestions({**NUMBERS, "time_of_day": "x" * 200}))
            self.assertEqual(calls, [])                            # the AI was never called
        finally:
            for p in reversed(patches):
                p.stop()

    def test_missing_field_is_not_sent(self):
        incomplete = dict(NUMBERS)
        del incomplete["engagement_pct"]
        self.assertFalse(check_whitelist(incomplete))


class TestStandardTips(unittest.TestCase):
    def test_tips_fit_the_situation(self):
        sad_class = {**NUMBERS, "top_emotions": {"sad": 40, "neutral": 30, "happy": 20},
                     "trend_last_5_min": "steady", "minute_of_lesson": 10, "time_of_day": "09:00"}
        tips = standard_suggestions(sad_class)
        self.assertEqual(len(tips), 3)
        for tip in tips:
            self.assertIn("many_sad", ai_assistant.TIPS_BY_ID[tip["tip_id"]]["fits"])
        self.assertIn("40% of faces look sad", tips[0]["why"])

    def test_tried_tips_are_not_repeated(self):
        first = [t["tip_id"] for t in standard_suggestions(NUMBERS)]
        second = [t["tip_id"] for t in standard_suggestions(NUMBERS, tried_ids=first)]
        self.assertEqual(set(first) & set(second), set())


class FakeAlert:
    def __init__(self, number, started_at, fired_at, ended_at=None):
        self.number, self.started_at, self.fired_at, self.ended_at = number, started_at, fired_at, ended_at


def class_seconds(start, seconds, engagement=40, low_share=40):
    return [{"time": start + s, "total": 20, "engagement_pct": engagement, "low_share_pct": low_share,
             "emotion_counts": {"sad": 8, "neutral": 8, "happy": 4}} for s in range(seconds)]


class TestSuggestionManager(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.manager = SuggestionManager(lambda event, data: self.events.append((event, data)))

    def wait_until_not_pending(self):
        for _ in range(100):
            if not self.manager.snapshot()["pending"]:
                return
            time.sleep(0.02)

    def start_alert(self, ai_answer):
        timeline = class_seconds(0, 300)
        alert = FakeAlert(1, started_at=240, fired_at=270)
        def slow_ai(numbers, tried):                                # like a real network call
            time.sleep(0.2)
            return ai_answer
        with mock.patch.object(ai_assistant, "get_suggestions", side_effect=slow_ai):
            self.manager.update(300, timeline, [alert], session_start=0)
            first = self.manager.snapshot()
            self.wait_until_not_pending()
        return first, timeline

    def test_standard_tips_at_once_then_ai(self):
        ai = json.loads(GOOD_ANSWER)
        first, _ = self.start_alert(ai)
        self.assertEqual(first["source"], "standard")               # shown immediately, no waiting
        self.assertEqual(len(first["items"]), 3)
        now = self.manager.snapshot()
        self.assertEqual(now["source"], "ai")                       # the AI answer replaced them
        self.assertEqual(now["items"], ai)
        self.assertEqual([e for e, _ in self.events], ["suggestions"])

    def test_without_ai_the_standard_tips_stay_and_are_saved_once(self):
        self.start_alert(None)
        self.assertEqual(self.manager.snapshot()["source"], "standard")
        self.assertEqual([e for e, _ in self.events], ["suggestions"])

    def test_tried_tip_measures_engagement_before_and_3_minutes_after(self):
        _, timeline = self.start_alert(None)
        tip = self.manager.snapshot()["items"][0]["tip_id"]
        self.assertTrue(self.manager.record_feedback(tip, "tried", 310, timeline))
        self.assertFalse(self.manager.record_feedback(tip, "tried", 311, timeline))    # only once
        feedback = self.events[-1][1]
        self.assertEqual((feedback["engagement_before"], feedback["reaction_seconds"]), (40, 40))
        better = class_seconds(0, 300) + class_seconds(300, 200, engagement=70, low_share=10)
        self.manager.update(400, better, [FakeAlert(1, 240, 270, ended_at=380)], 0)      # 90 s later: not yet
        self.assertNotIn("tip_result", [e for e, _ in self.events])
        self.manager.update(490, better, [FakeAlert(1, 240, 270, ended_at=380)], 0)      # 3 minutes later
        result = self.events[-1]
        self.assertEqual(result[0], "tip_result")
        self.assertEqual(result[1]["engagement_after"], 70)
        self.assertIn(tip, self.manager.tried_ids)                  # sent to the AI next time

    def test_unknown_tip_or_answer_is_refused(self):
        _, timeline = self.start_alert(None)
        self.assertFalse(self.manager.record_feedback("made_up_tip", "tried", 310, timeline))
        tip = self.manager.snapshot()["items"][0]["tip_id"]
        self.assertFalse(self.manager.record_feedback(tip, "maybe", 310, timeline))

    def test_no_alert_no_suggestions(self):
        with mock.patch.object(ai_assistant, "get_suggestions") as ai:
            self.manager.update(100, class_seconds(0, 100), [], session_start=0)
            ai.assert_not_called()
        self.assertIsNone(self.manager.snapshot())


class TestSuggestionTimer(unittest.TestCase):
    def test_call_on_alert_start_then_at_most_every_2_minutes(self):
        timer = SuggestionTimer()
        self.assertFalse(timer.should_call(None, now=0))           # no alert: no call
        self.assertTrue(timer.should_call(1, now=0))               # alert 1 starts
        timer.remember(1, [{"action": "x"}], now=0)
        self.assertFalse(timer.should_call(1, now=60))             # too soon
        self.assertTrue(timer.should_call(1, now=config.AI_MIN_SECONDS_BETWEEN_CALLS))
        timer.remember(1, None, now=config.AI_MIN_SECONDS_BETWEEN_CALLS)
        self.assertEqual(timer.last_suggestions, [{"action": "x"}])   # failed call keeps the old answer
        self.assertTrue(timer.should_call(2, now=150))             # a new alert: call at once


if __name__ == "__main__":
    unittest.main()
