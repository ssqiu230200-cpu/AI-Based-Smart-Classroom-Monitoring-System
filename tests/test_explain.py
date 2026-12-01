# Tests for upgrade Step B: explainable alerts
#  - the reason numbers come from the class numbers of the last minute (emotion, rising, head direction)
#  - the short English reason ("Why low: 50% looking away · 30% sad · sad rising")
#  - alerts and Watch / Act Coach messages carry the reason only when config.EXPLAIN_ALERTS is on
#  - saved with the alert (JSON numbers + English text) and shown by the Alerts page ("Why?")
#  - texts in 3 languages, nothing changes when the switch is off
# Run from the project folder:  python -m unittest tests.test_explain -v

import json
import os
import tempfile
import time
import unittest

import config
from core import explain
from core.coach import Coach
from core.engine import BaseEngine
from web import db
from web.history import SessionSaver, alerts_report

SAVED_SWITCHES = ("EXPLAIN_ALERTS", "AI_PROVIDER", "COACH")


def record(t, total=20, low=8, emotions=None, head=None, not_readable=0):
    """One second of class numbers like engine.timeline_record makes them."""
    emotions = emotions or {"sad": 6, "angry": 2, "neutral": 6, "happy": 6}
    row = {"time": t, "total": total, "high": total - low - 6, "medium": 6, "low": low,
           "engagement_pct": 50.0, "low_share_pct": 100 * low / total if total else 0.0, "emotion_counts": emotions,
           "activity": "lecture", "minute": "09:00", "clock": "09:00:00", "most_common_emotion": "sad"}
    if head is not None:
        row["head_counts"], row["not_readable"] = head, not_readable
    return row


def low_student(number):
    return {"id": f"S{number:02d}", "name": f"Student {number:02d}", "box": (0, 0, 50, 50), "emotion": "sad",
            "confidence": 90.0, "level": "Low", "participating": False, "engaged_pct": 0.0}


class SwitchTestCase(unittest.TestCase):
    def setUp(self):
        self.saved = {name: getattr(config, name) for name in SAVED_SWITCHES}
        config.AI_PROVIDER = "off"                    # never call an online AI in a test

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(config, name, value)


class TestReasonNumbers(unittest.TestCase):
    def test_numbers_from_the_last_minute(self):
        now = 10_000.0
        earlier = [record(now - 240 + i, emotions={"sad": 1, "neutral": 10, "happy": 9}) for i in range(30)]
        recent = [record(now - 59 + i, head={"facing": 8, "down": 2, "side": 10}, not_readable=2) for i in range(60)]
        numbers = explain.reason_numbers(earlier + recent, now)
        self.assertEqual(numbers["low_pct"], 40.0)
        self.assertEqual(numbers["emotions"], {"sad": 30.0, "angry": 10.0})
        self.assertEqual((numbers["top_emotion"], numbers["top_emotion_pct"]), ("sad", 30.0))
        self.assertEqual((numbers["rising"], numbers["rising_points"]), ("sad", 25.0))   # 5% -> 30%
        self.assertEqual(numbers["head"], {"facing": 40.0, "down": 10.0, "side": 50.0})
        self.assertEqual(numbers["not_readable_pct"], 10.0)
        self.assertEqual(explain.reason_text(numbers), "Why low: 50% looking away · 30% sad · sad rising")

    def test_without_head_direction_and_without_history(self):
        now = 10_000.0
        numbers = explain.reason_numbers([record(now - i) for i in range(30)], now)
        self.assertIsNone(numbers["head"])
        self.assertIsNone(numbers["rising"])                    # nothing to compare with yet
        self.assertEqual(explain.reason_text(numbers), "Why low: 30% sad")

    def test_mixed_small_emotions_fall_back_to_the_low_share(self):
        now = 10_000.0
        mixed = {"sad": 2, "angry": 2, "fear": 2, "disgust": 2, "neutral": 6, "happy": 6}
        numbers = explain.reason_numbers([record(now - i, emotions=mixed) for i in range(30)], now)
        self.assertIsNone(numbers["top_emotion"])                # every low emotion only 10%
        self.assertEqual(explain.reason_text(numbers), "Why low: 40% low engagement")

    def test_no_faces_no_reason(self):
        self.assertIsNone(explain.reason_numbers([record(1.0, total=0, low=0, emotions={})], 2.0))
        self.assertIsNone(explain.reason_text(None))

    def test_only_class_numbers_never_a_student(self):
        now = 10_000.0
        numbers = explain.reason_numbers([record(now - i) for i in range(10)], now)
        text = json.dumps(numbers)
        for word in ("S01", "Student", "box", "image", "jpeg"):
            self.assertNotIn(word, text)


class TestAlertsAndCoach(SwitchTestCase):
    def engine_with_alert(self):
        engine = BaseEngine()
        engine.session_start = time.time() - 600            # a lesson that started 10 minutes ago
        engine.alert_monitor.trigger_seconds = 0
        engine._publish([low_student(n) for n in range(1, 5)], None, 0.0, 0.0, "640x480")
        return engine

    def test_alert_gets_a_reason_when_switched_on(self):
        config.EXPLAIN_ALERTS = True
        snapshot = self.engine_with_alert().snapshot()
        reason = snapshot["active_alert"]["explain"]
        self.assertEqual((reason["low_pct"], reason["top_emotion"]), (100.0, "sad"))

    def test_switched_off_nothing_new(self):
        config.EXPLAIN_ALERTS = False
        engine = self.engine_with_alert()
        self.assertNotIn("explain", engine.snapshot()["active_alert"])
        self.assertIsNone(engine.alert_monitor.active_alert.explain)

    def test_watch_and_act_coach_messages_get_a_reason(self):
        config.EXPLAIN_ALERTS, config.COACH = True, True
        now = 10_000.0
        coach = Coach()
        coach.reset(now - 3600)
        timeline = [record(now - i) for i in range(60)]
        message = coach.ask(now, timeline, [])
        self.assertEqual(message["level"], "Act")                # 40% low > threshold
        self.assertEqual(message["explain"]["top_emotion"], "sad")
        config.EXPLAIN_ALERTS = False
        self.assertNotIn("explain", coach.ask(now, timeline, []))


class TestSavedWithTheAlert(SwitchTestCase):
    def setUp(self):
        super().setUp()
        self.folder = tempfile.TemporaryDirectory()
        self.real_db_path = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()

    def tearDown(self):
        config.DATABASE_PATH = self.real_db_path
        self.folder.cleanup()
        super().tearDown()

    def save_lesson(self, with_reason):
        saver = SessionSaver()
        start = 1_000_000.0
        saver("session_started", {"started_at": start, "class_name": "Class 1", "demo": False})
        numbers = explain.reason_numbers([record(start + i) for i in range(60)], start + 59)
        alert = {"number": 1, "started_at": start + 10, "fired_at": start + 40, "ended_at": start + 59,
                 "peak_low_pct": 40.0, "peak_at": start + 50, "not_participating": 8, "total": 20,
                 "main_emotion": "sad"}
        if with_reason:
            alert.update({"explain": numbers, "explain_text": explain.reason_text(numbers)})
        saver("record", {"record": record(start + 59), "alert": alert})
        saver("session_stopped", {"ended_at": start + 60})
        return saver.session_id

    def test_numbers_and_text_saved_and_shown(self):
        session_id = self.save_lesson(with_reason=True)
        saved = db.get_alerts(session_id)[0]
        self.assertEqual(saved["why_text"], "Why low: 30% sad")
        self.assertEqual(json.loads(saved["why_numbers"])["top_emotion"], "sad")
        row = alerts_report(session_id, 25)["alerts"][0]
        self.assertEqual((row["number"], row["explain"]["low_pct"]), (1, 40.0))

    def test_old_alerts_without_reason(self):
        session_id = self.save_lesson(with_reason=False)
        self.assertIsNone(db.get_alerts(session_id)[0]["why_text"])
        self.assertNotIn("explain", alerts_report(session_id, 25)["alerts"][0])

    def test_columns_are_text_only(self):
        with db.connect() as connection:
            kinds = {c["name"]: c["type"] for c in connection.execute("PRAGMA table_info(alerts)")}
        self.assertEqual((kinds["why_numbers"], kinds["why_text"]), ("TEXT", "TEXT"))


class TestDashboard(unittest.TestCase):
    def test_switch_is_off_by_default(self):
        with open(os.path.join(config.BASE_DIR, "config.py"), encoding="utf-8") as f:
            self.assertIn("EXPLAIN_ALERTS = False", f.read())

    def test_texts_in_three_languages(self):
        keys = ("why_low", "looking_away", "emotion_pct", "rising", "rising_points", "not_readable", "low_share",
                "why_button", "emotion_row", "head_row", "eyes_row", "not_measured", "no_low_emotion", "head_pcts",
                "share_of_faces")
        for lang in ("en", "ckb", "ms"):
            with open(os.path.join(config.BASE_DIR, "translations", f"{lang}.json"), encoding="utf-8") as f:
                texts = json.load(f)
            for key in keys:
                self.assertIn(f"explain.{key}", texts, (lang, key))
            self.assertIn("{text}", texts["explain.why_low"], lang)

    def test_same_rules_in_the_browser(self):
        # common.js writes the sentence from the numbers with the same 20% rule as core/explain.py
        with open(os.path.join(config.BASE_DIR, "web", "static", "js", "common.js"), encoding="utf-8") as f:
            script = f.read()
        self.assertIn(f"const EXPLAIN_MIN_PCT = {config.EXPLAIN_MIN_PCT};", script)
        for key in ("explain.looking_away", "explain.emotion_pct", "explain.rising", "explain.not_readable",
                    "explain.low_share", "explain.why_low"):
            self.assertIn(key, script)

    def test_reason_hidden_in_discreet_mode(self):
        with open(os.path.join(config.BASE_DIR, "web", "static", "js", "live.js"), encoding="utf-8") as f:
            script = f.read()
        self.assertIn('const reason = discreet || !show ? ""', script)
        with open(os.path.join(config.BASE_DIR, "web", "templates", "live.html"), encoding="utf-8") as f:
            self.assertIn('id="alert-reason" hidden', f.read())


if __name__ == "__main__":
    unittest.main()
