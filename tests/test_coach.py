# Tests for the final plan Step 5: Teaching mode - the Coach decides WHEN to speak
# Run from the project folder:  python -m unittest discover tests -v

import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import config
from app import app
from core.coach import Coach, level_for
from core.demo import DemoEngine
from database import db

START = 1_800_000_000.0           # lesson start (seconds)
FETCH = {"X-Requested-With": "fetch"}


def timeline(until, engagement, low_share=10, step=5, emotions=None):
    """Per-second-like class records from the lesson start until `until` (one every `step` s).
    engagement(t) and low_share(t) are functions of seconds since the start (or fixed numbers)."""
    records = []
    for t in range(0, int(until - START) + 1, step):
        e = engagement(t) if callable(engagement) else engagement
        low = low_share(t) if callable(low_share) else low_share
        records.append({"time": START + t, "total": 20, "high": 8, "medium": 8, "low": 4,
                        "engagement_pct": e, "low_share_pct": low,
                        "emotion_counts": emotions or {"happy": 8, "neutral": 8, "sad": 4}})
    return records


def alert(number, started, ended=None):
    return SimpleNamespace(number=number, started_at=started, fired_at=started + 60, ended_at=ended)


def at(minutes):
    return START + 60 * minutes


class CoachTestCase(unittest.TestCase):
    def setUp(self):
        self.coach = Coach()
        self.coach.reset(START)


class TestWhen(CoachTestCase):
    def test_silent_in_the_first_and_last_5_minutes(self):
        now = at(3)
        self.assertIsNone(self.coach.update(now, timeline(now, 35, 40), [alert(1, now - 60)]))
        now = at(config.LESSON_LENGTH_MINUTES - 3)
        self.assertIsNone(self.coach.update(now, timeline(now, 35, 40), [alert(2, now - 60)]))

    def test_urgent_when_an_alert_starts(self):
        now = at(12)
        records = timeline(now, lambda t: 60 if t < 600 else 38, 35)
        message = self.coach.update(now, records, [alert(1, now - 60)])
        self.assertEqual((message["kind"], message["level"]), ("urgent", "Act"))
        self.assertEqual(message["headline"], "Engagement 38% ▼")
        self.assertTrue(message["action"])                     # ONE action ...
        self.assertTrue(message["why"])                        # ... with a short why
        self.assertTrue(message["sound"])
        self.assertIsNone(self.coach.update(now + 1, records, [alert(1, now - 60)]))   # said only once

    def test_urgent_uses_the_tip_already_shown_for_the_alert(self):
        now = at(12)
        shown = [{"tip_id": "pair_work", "action": "Pairs for 2 minutes.", "why": "33% look low."}]
        message = self.coach.update(now, timeline(now, 38, 35), [alert(1, now - 60)], preferred=shown)
        self.assertEqual(message["tip_id"], "pair_work")

    def test_max_one_sound_every_3_minutes(self):
        now = at(12)
        first = self.coach.update(now, timeline(now, 38, 35), [alert(1, now - 60)])
        second = self.coach.update(now + 90, timeline(now + 90, 38, 35), [alert(1, now - 60, now + 30),
                                                                         alert(2, now + 60)])
        self.assertTrue(first["sound"])
        self.assertEqual(second["kind"], "urgent")
        self.assertFalse(second["sound"])

    def test_never_the_same_tip_twice_in_10_minutes(self):
        now = at(12)
        first = self.coach.update(now, timeline(now, 38, 35), [alert(1, now - 60)])
        second = self.coach.update(now + 240, timeline(now + 240, 38, 35),
                                   [alert(1, now - 60, now + 100), alert(2, now + 200)])
        self.assertNotEqual(first["tip_id"], second["tip_id"])

    def test_class_check_every_10_minutes(self):
        now = at(10)
        records = timeline(now, lambda t: 64 if t < 480 else 52)      # a drop in the last 2 minutes
        message = self.coach.update(now, records, [])
        self.assertEqual((message["kind"], message["level"]), ("check", "Watch"))
        self.assertEqual(message["headline"], "Last 10 min: 64% → 52% ▼")
        self.assertTrue(message["sound"])
        self.assertIsNone(self.coach.update(now + 60, records, []))   # next check only in 10 minutes

    def test_good_class_check_is_silent(self):
        now = at(10)
        message = self.coach.update(now, timeline(now, 68), [])
        self.assertEqual(message["level"], "Good")
        self.assertFalse(message["sound"])

    def test_class_check_off(self):
        with mock.patch.object(config, "COACH_CHECK_MINUTES", 0):
            self.assertIsNone(self.coach.update(at(10), timeline(at(10), 52), []))

    def test_good_news_after_a_tip(self):
        now = at(12)
        self.coach.update(now, timeline(now, 40, 35), [alert(1, now - 60)])
        later = now + 180                                     # the automatic 3-minute check
        records = timeline(later, lambda t: 40 if t < 12 * 60 else 56)
        message = self.coach.update(later, records, [alert(1, now - 60, now + 60)])
        self.assertEqual((message["kind"], message["level"]), ("good", "Good"))
        self.assertIn("it worked", message["headline"])
        self.assertFalse(message["sound"])                    # good news is silent

    def test_quiet_15_minutes(self):
        now = at(12)
        self.coach.quiet(now)
        self.assertIsNone(self.coach.update(now + 60, timeline(now + 60, 38, 35), [alert(1, now)]))
        self.assertEqual(self.coach.snapshot(now + 60)["quiet_minutes_left"], 14)
        self.assertEqual(self.coach.ask(now + 60, timeline(now + 60, 38, 35), [])["kind"], "on_demand")

    def test_on_demand_always_answers_and_is_silent(self):
        now = at(2)                                            # even in the first 5 minutes
        message = self.coach.ask(now, timeline(now, 50, 20), [])
        self.assertEqual(message["kind"], "on_demand")
        self.assertTrue(message["action"])
        self.assertFalse(message["sound"])

    def test_coach_switched_off(self):
        with mock.patch.object(config, "COACH", False):
            self.assertIsNone(self.coach.update(at(12), timeline(at(12), 38, 35), [alert(1, at(11))]))

    def test_levels(self):
        self.assertEqual(level_for(35, None, 10), "Act")
        self.assertEqual(level_for(60, None, 30), "Act")           # above the alert threshold
        self.assertEqual(level_for(60, -10, 10), "Watch")
        self.assertEqual(level_for(50, 0, 10), "Watch")
        self.assertEqual(level_for(65, 2, 10), "Good")


class TestRestFirst(CoachTestCase):
    def test_long_time_without_a_break_gives_a_rest_first(self):
        now = at(45)
        message = self.coach.update(now, timeline(now, 45, 35), [alert(1, now - 60)])
        self.assertIn(message["tip_id"], ("stretch_break", "water_break"))
        self.assertIn("Signs of fatigue", message["why"])
        self.assertIn("45 minutes without a break", message["why"])

    def test_falling_for_10_minutes_gives_a_rest_first(self):
        now = at(20)
        records = timeline(now, lambda t: 70 if t < 600 else 70 - (t - 600) / 600 * 20)    # 70% -> 50%
        message = self.coach.update(now, records, [alert(1, now - 60)])
        self.assertIn("falling for about 10 minutes", message["why"])

    def test_rest_at_most_every_20_minutes_and_break_taken_resets(self):
        now = at(42)
        self.coach.update(now, timeline(now, 45, 35), [alert(1, now - 60)])
        later = now + 600
        second = self.coach.update(later, timeline(later, 45, 35), [alert(1, now - 60, now), alert(2, later - 60)])
        self.assertNotIn(second["tip_id"], ("stretch_break", "water_break"))
        self.coach.break_taken(later)
        self.assertEqual(self.coach.snapshot(later)["minutes_without_break"], 0)

    def test_never_rest_during_a_quiz(self):
        self.coach.activity = "quiz"
        now = at(45)
        self.assertIsNone(self.coach.update(now, timeline(now, 45, 35), [alert(1, now - 60)]))  # no messages
        message = self.coach.ask(now, timeline(now, 45, 35), [])                               # F9 still works
        self.assertNotIn(message["tip_id"], ("stretch_break", "water_break"))


class TestButtons(CoachTestCase):
    """Step 6: I'll try it, Another idea, Quiet / Resume."""

    def test_another_idea_gives_a_different_action_for_the_same_situation(self):
        now = at(12)
        first = self.coach.update(now, timeline(now, 38, 35), [alert(1, now - 60)])
        other = self.coach.another(now + 20, timeline(now + 20, 38, 35), [alert(1, now - 60)])
        self.assertEqual(other["kind"], "another")
        self.assertEqual(other["headline"], first["headline"])
        self.assertNotEqual(other["tip_id"], first["tip_id"])
        self.assertFalse(other["sound"])

    def test_another_idea_without_a_message_answers_like_f9(self):
        self.assertEqual(self.coach.another(at(8), timeline(at(8), 50), [])["kind"], "on_demand")

    def test_ill_try_it_marks_the_message(self):
        now = at(12)
        message = self.coach.update(now, timeline(now, 38, 35), [alert(1, now - 60)])
        self.coach.mark_tried(message["tip_id"])
        self.assertEqual(self.coach.snapshot(now)["latest"]["answer"], "tried")

    def test_resume_ends_quiet(self):
        self.coach.quiet(at(12))
        self.coach.resume()
        self.assertEqual(self.coach.snapshot(at(12))["quiet_minutes_left"], 0)
        self.assertIsNotNone(self.coach.update(at(12), timeline(at(12), 38, 35), [alert(1, at(11))]))


class TestCoachInTheApp(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.real_db_path = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()
        self.engine = DemoEngine(seed=0)
        app.config["ENGINE"] = self.engine
        app.config["TESTING"] = True
        self.client = app.test_client()
        self.client.post("/login", data={"email": "teacher@smartclassroom.local",
                                         "password": "tpass4821", "role": "Teacher"})

    def tearDown(self):
        self.engine.stop_session()
        config.DATABASE_PATH = self.real_db_path
        self.folder.cleanup()

    def test_buttons(self):
        self.assertEqual(self.client.post("/api/coach/ask", headers=FETCH).status_code, 400)   # no session
        self.engine.start_session()
        response = self.client.post("/api/coach/ask", headers=FETCH).get_json()
        self.assertTrue(response["ok"])
        self.assertEqual(response["message"]["kind"], "on_demand")
        self.assertTrue(self.client.post("/api/coach/quiet", headers=FETCH).get_json()["ok"])
        self.assertTrue(self.client.post("/api/coach/break", headers=FETCH).get_json()["ok"])
        coach = self.client.get("/api/live").get_json()["coach"]
        self.assertEqual(coach["quiet_minutes_left"], config.COACH_QUIET_MINUTES)
        self.assertEqual(coach["latest"]["kind"], "on_demand")
        self.assertTrue(self.client.post("/api/coach/resume", headers=FETCH).get_json()["ok"])
        self.assertTrue(self.client.post("/api/coach/another", headers=FETCH).get_json()["ok"])

    def test_ill_try_it_is_saved_once(self):
        self.engine.start_session()
        tried = lambda: self.client.post("/api/coach/tried", json={"tip_id": "quick_question"}, headers=FETCH)
        self.assertEqual(tried().status_code, 200)
        self.assertEqual(tried().status_code, 400)                       # already noted
        self.assertIn("quick_question", self.engine.suggestions.tried_ids)
        self.assertEqual(self.client.post("/api/coach/tried", json={"tip_id": "not_a_tip"},
                                          headers=FETCH).status_code, 400)

    def test_status_for_every_page(self):
        status = self.client.get("/api/coach/status").get_json()
        # class_name: for the phone top bar (online plan Step 4)
        self.assertEqual(set(status), {"running", "sound", "discreet", "coach", "class_name"})
        self.assertTrue(status["coach"]["enabled"])
        self.assertEqual(app.test_client().get("/api/coach/status").status_code, 401)     # not signed in

    def test_live_page_has_the_coach_buttons(self):
        saved, config.AI_ASSISTANT = config.AI_ASSISTANT, True    # the code still works when switched on
        try:
            page = self.client.get("/live").data.decode()
        finally:
            config.AI_ASSISTANT = saved
        for part in ("coach-try", "I'll try it", "Another idea", "Quiet 15 min", "#what-can-i-do", "F9",
                     "Break taken", "COACH_ENABLED = true"):
            self.assertIn(part, page)
        self.assertIn('id="what-can-i-do"', self.client.get("/alerts").data.decode())


if __name__ == "__main__":
    unittest.main()
