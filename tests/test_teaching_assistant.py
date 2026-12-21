# Tests for Part 1 (2026-11-22): lesson data per minute, instant feedback, the stronger F9 answer,
# Records, the AI Teaching Assistant report and the head of department's weekly overview.
# Run from the project folder:  python -m unittest tests.test_teaching_assistant -v

import json
import os
import sqlite3
import tempfile
import time
import unittest
from unittest import mock

import config
from core import f9_answer
from core.coach import Coach
from core.engagement import EMOTIONS
from core.instant_feedback import InstantFeedback
from web import lesson_report
from database import db
from web.history import minute_extras

NOW = 1_800_000_000.0


def record(t, emotions, total=None, engagement=60.0, head=None, **extra):
    """One per-second class record like core/engine.timeline_record makes it."""
    counts = {e: 0 for e in EMOTIONS}
    counts.update(emotions)
    total = sum(counts.values()) if total is None else total
    r = {"time": t, "total": total, "high": 0, "medium": total, "low": 0, "engagement_pct": engagement,
         "low_share_pct": 0.0, "emotion_counts": counts}
    if head:
        r["head_counts"] = head
    r.update(extra)
    return r


def seconds(start, end, emotions, **kw):
    return [record(NOW - age, emotions, **kw) for age in range(end, start, -1)]


# ---------------- A) data per minute ----------------

class TestMinuteExtras(unittest.TestCase):
    def test_head_and_far_share(self):
        rows = [record(NOW + i, {"neutral": 4}, head={"facing": 2, "down": 1, "side": 1}, far=1, low_quality=1)
                for i in range(60)]
        extras = minute_extras(rows)
        self.assertEqual(extras["head"], {"facing": 50.0, "down": 25.0, "side": 25.0})
        self.assertEqual(extras["far_share"], 25.0)
        self.assertEqual(extras["skipped"]["dark"], 1)

    def test_no_head_direction(self):
        self.assertNotIn("head", minute_extras([record(NOW, {"happy": 2})]))


class TestSafeMigration(unittest.TestCase):
    """An older database (without the new columns) keeps all its rows; the columns are only added."""

    def test_old_rows_kept(self):
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "old.db")
        old = sqlite3.connect(path)
        old.execute("CREATE TABLE session_minutes (session_id INTEGER NOT NULL, time REAL NOT NULL, "
                    "students_detected REAL NOT NULL, high_count REAL NOT NULL, medium_count REAL NOT NULL, "
                    "low_count REAL NOT NULL, low_share REAL NOT NULL, engagement_pct REAL NOT NULL, emotions TEXT NOT NULL)")
        old.execute("CREATE TABLE coach_messages (session_id INTEGER NOT NULL, time REAL NOT NULL, kind TEXT NOT NULL, "
                    "level TEXT, engagement INTEGER, tip_id TEXT, sound INTEGER NOT NULL)")
        old.execute("INSERT INTO session_minutes VALUES (1, 1.0, 3, 1, 1, 1, 33, 50, '{}')")
        old.execute("INSERT INTO coach_messages VALUES (1, 1.0, 'check', 'Good', 60, NULL, 0)")
        old.commit()
        old.close()
        with mock.patch.object(config, "DATABASE_PATH", path):
            db.init_db()
            with db.connect() as connection:
                minutes = connection.execute("SELECT * FROM session_minutes").fetchall()
                columns = {r["name"] for r in connection.execute("PRAGMA table_info(session_minutes)")}
                coach = connection.execute("SELECT * FROM coach_messages").fetchall()
                tables = {r["name"] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertEqual(len(minutes), 1)
        self.assertEqual(minutes[0]["engagement_pct"], 50)
        self.assertTrue({"head", "far_share", "skipped"} <= columns)
        self.assertEqual(len(coach), 1)
        self.assertIn("instant_alerts", tables)


# ---------------- B) instant feedback ----------------

class TestInstantFeedback(unittest.TestCase):
    def setUp(self):
        self.watch = InstantFeedback()

    def rising(self, now=NOW):
        before = [record(now - age, {"neutral": 9, "sad": 1}) for age in range(120, 59, -1)]     # 10% negative
        recent = [record(now - age, {"neutral": 6, "sad": 4}) for age in range(30, -1, -1)]      # 40% negative
        return before + recent

    def test_negative_rise_fires_with_one_tip(self):
        alert = self.watch.update(NOW, self.rising())
        self.assertEqual(alert["kind"], "negative_rise")
        self.assertEqual((alert["numbers"]["before"], alert["numbers"]["now"]), (10, 40))
        self.assertIn("estimated", alert["message"])
        self.assertEqual(alert["tip"], "Slow down and give an example.")
        self.assertFalse(alert["sound"])                                 # no sound by default

    def test_cooldown_two_minutes(self):
        self.assertIsNotNone(self.watch.update(NOW, self.rising()))
        self.assertIsNone(self.watch.update(NOW + 60, self.rising(NOW + 60)))
        self.assertIsNotNone(self.watch.update(NOW + 121, self.rising(NOW + 121)))

    def test_one_odd_second_never_fires(self):
        steady = [record(NOW - age, {"neutral": 10}) for age in range(120, 0, -1)]
        steady.append(record(NOW, {"sad": 10}))                          # one sad second
        self.assertIsNone(self.watch.update(NOW, steady))

    def test_engagement_drop(self):
        timeline = ([record(NOW - age, {"neutral": 5}, engagement=75) for age in range(120, 59, -1)]
                    + [record(NOW - age, {"neutral": 5}, engagement=50) for age in range(30, -1, -1)])
        self.assertEqual(self.watch.update(NOW, timeline)["kind"], "engagement_drop")

    def test_mute_for_this_lesson(self):
        self.watch.mute(True)
        alert = self.watch.update(NOW, self.rising())
        self.assertFalse(alert["shown"])                                 # still saved, but not shown
        self.watch.reset()
        self.assertFalse(self.watch.snapshot()["muted"])                 # a new lesson starts unmuted

    def test_quiz_is_quiet(self):
        self.assertIsNone(self.watch.update(NOW, self.rising(), activity="quiz"))

    def test_capture_message(self):
        alert = self.watch.capture_happened(NOW, "sad")
        self.assertIn("A negative emotion (sad) was captured at", alert["message"])
        self.assertIn("Review it later", alert["message"])


class TestEngineTellsInstant(unittest.TestCase):
    def test_listener_gets_instant_event(self):
        from core.engine import BaseEngine
        engine = BaseEngine()
        events = []
        engine.listener = lambda event, data: events.append(event)
        engine.instant.capture_happened = lambda now, emotion: {"kind": "capture", "time": now}
        engine.tell_capture("sad")
        self.assertIn("instant", events)
        self.assertIn("instant", engine.snapshot())


# ---------------- C) the F9 answer ----------------

class TestF9Answer(unittest.TestCase):
    def test_too_little_data(self):
        details = f9_answer.build([record(NOW, {"happy": 1})], NOW)
        self.assertTrue(details["too_little"])
        self.assertIn("Too little data", details["too_little_text"])

    def test_sad_and_fear_mean_hard_topic(self):
        timeline = seconds(0, 60, {"sad": 3, "fear": 1, "neutral": 2})
        timeline += [record(NOW - age, {"neutral": 5}) for age in range(360, 240, -1)]
        d = f9_answer.build(timeline, NOW)
        self.assertEqual(d["rule"], "hard_topic")
        self.assertEqual(d["main_tip"], "Slow down and give an example.")
        self.assertEqual(len(d["extra_tips"]), 2)
        self.assertEqual(d["mix"][0]["emotion"], "sad")                  # biggest first
        self.assertAlmostEqual(sum(m["pct"] for m in d["mix"]), 100, delta=0.5)
        self.assertEqual(d["change"]["group"], "sad + fear")
        self.assertEqual((d["change"]["before"], d["change"]["now"]), (0, 67))
        self.assertIn("estimated", d["reliability"].lower())

    def test_neutral_and_looking_away_mean_low_interest(self):
        timeline = seconds(0, 60, {"neutral": 4}, head={"facing": 2, "side": 2})
        self.assertEqual(f9_answer.build(timeline, NOW)["rule"], "low_interest")

    def test_happy_and_surprise(self):
        self.assertEqual(f9_answer.build(seconds(0, 60, {"happy": 5}), NOW)["rule"], "going_well")
        self.assertEqual(f9_answer.build(seconds(0, 60, {"surprise": 2, "neutral": 3}), NOW)["rule"], "good_moment")

    def test_skipped_faces(self):
        d = f9_answer.build(seconds(0, 60, {"neutral": 3}, total=5, low_quality=1, not_readable=1), NOW)
        self.assertEqual(d["skipped"]["dark"], 1)
        self.assertEqual(d["skipped"]["turned"], 1)

    def test_coach_ask_has_details(self):
        coach = Coach()
        coach.reset(NOW - 600)
        message = coach.ask(NOW, seconds(0, 60, {"sad": 3, "neutral": 2}), [])
        self.assertEqual(message["kind"], "on_demand")
        self.assertEqual(message["action"], message["details"]["main_tip"])
        self.assertIsNone(message["tip_id"])


# ---------------- D/E/F) Records + lesson report ----------------

class ReportDatabase(unittest.TestCase):
    """A small database with real-looking (made-up for the test) class numbers: 2 teachers, 1 class each."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.patch = mock.patch.object(config, "DATABASE_PATH", os.path.join(self.folder, "t.db"))
        self.patch.start()
        db.init_db()
        self.teacher = db.get_user_by_email(db.DEFAULT_ACCOUNTS[0]["email"])
        self.other = db.get_user(db.create_user("Other Teacher", "other@school.edu", "Other-pass-1"))
        self.class_a = db.list_classes(self.teacher["id"])[0]["id"]
        self.class_b = db.create_class(self.other["id"], "B200", "Other Class")

    def tearDown(self):
        self.patch.stop()

    def lesson(self, teacher, class_id, start, minutes=20, sad_minutes=(), engagement=60.0, coach_at=None):
        sid = db.start_session(start, "class", False, teacher, class_id)
        for m in range(minutes):
            sad = m in sad_minutes
            emotions = {e: 0 for e in EMOTIONS}
            emotions.update({"sad": 2, "neutral": 2} if sad else {"neutral": 3, "happy": 1})
            db.add_minute(sid, {"time": start + 60 * m, "students_detected": 4, "high_count": 1, "medium_count": 3,
                                "low_count": 0, "low_share": 0, "engagement_pct": engagement - (20 if sad else 0),
                                "emotions": emotions, "head": {"facing": 75.0, "side": 25.0}, "far_share": 0.0})
            for s in range(0, 60, 5):
                db.add_record(sid, {"time": start + 60 * m + s, "total": 4, "high": 1, "medium": 3, "low": 0,
                                    "engagement_pct": engagement - (20 if sad else 0), "low_share_pct": 0,
                                    "emotion_counts": emotions})
        if coach_at is not None:
            db.save_coach_message(sid, {"time": start + coach_at, "kind": "check", "level": "Watch", "engagement": 50,
                                        "tip_id": None, "sound": False, "action": "Ask the class a question."})
        db.end_session(sid, start + 60 * minutes)
        db.save_summary(sid, {"teacher_id": teacher, "class_id": class_id, "started_at": start,
                              "duration_minutes": minutes, "avg_students": 4, "avg_engagement": engagement,
                              "high_pct": 25, "medium_pct": 75, "low_pct": 0,
                              "emotion_totals": {"neutral": 10, "happy": 2, "sad": 1}, "alerts_count": 0,
                              "longest_low_period": 0})
        return sid


class TestRecords(ReportDatabase):
    def test_rows_and_negative_moments(self):
        sid = self.lesson(self.teacher["id"], self.class_a, NOW, sad_minutes=(3, 4, 10))
        row = lesson_report.lesson_rows(self.teacher["id"])[0]
        self.assertEqual(row["id"], sid)
        self.assertEqual(row["negative_moments"], 2)                    # minutes 3-4 = one moment, 10 = another
        self.assertEqual(row["main_emotion"], "neutral")
        self.assertEqual((row["captures"], row["accepted"]), (0, 0))

    def test_teacher_sees_only_own_lessons(self):
        self.lesson(self.teacher["id"], self.class_a, NOW)
        other = self.lesson(self.other["id"], self.class_b, NOW + 3600)
        self.assertEqual({r["id"] for r in lesson_report.lesson_rows(self.teacher["id"])} & {other}, set())
        self.assertIsNone(lesson_report.build_report(other, teacher_id=self.teacher["id"]))
        self.assertEqual(len(lesson_report.lesson_rows(None)), 2)       # head of department: all

    def test_filters(self):
        self.lesson(self.teacher["id"], self.class_a, NOW)
        self.assertEqual(lesson_report.lesson_rows(None, emotion="sad"), [])
        self.assertEqual(len(lesson_report.lesson_rows(None, class_id=self.class_a)), 1)

    def test_csv_numbers_only(self):
        self.lesson(self.teacher["id"], self.class_a, NOW)
        text = lesson_report.records_csv(lesson_report.lesson_rows(None))
        self.assertIn("Accepted cases", text)
        for word in ("image", "photo", "anon_id", "S01"):
            self.assertNotIn(word, text)


class TestLessonReport(ReportDatabase):
    def test_report_parts(self):
        for i in range(3):                                              # 3 earlier lessons -> patterns
            self.lesson(self.teacher["id"], self.class_a, NOW - 86400 * (i + 1), engagement=50 + i)
        sid = self.lesson(self.teacher["id"], self.class_a, NOW, sad_minutes=(15, 16, 17), coach_at=600)
        r = lesson_report.build_report(sid, teacher_id=self.teacher["id"])
        self.assertEqual(len(r["minutes"]), 20)
        self.assertEqual(len(r["weakest"]), 3)
        self.assertEqual(r["weakest"][0]["engagement"], 40)
        self.assertEqual(len(r["moments"]), 1)
        self.assertTrue(r["effects"][0]["enough"])                       # 5 min before and after with numbers
        self.assertIsNotNone(r["compared"])
        self.assertTrue(r["patterns"]["enough"])
        self.assertEqual(len(r["tips"]), 3)
        self.assertEqual(set(r["answers"]), {"lowest", "better", "helped", "change"})
        self.assertIn("after", r["answers"]["helped"].lower())

    def test_short_lesson_not_enough_data(self):
        sid = self.lesson(self.teacher["id"], self.class_a, NOW, minutes=3, coach_at=60)
        r = lesson_report.build_report(sid)
        self.assertFalse(r["effects_enough"])
        self.assertFalse(r["patterns"]["enough"])                       # fewer than 3 lessons
        self.assertIn("Not enough data", r["answers"]["helped"])

    def test_never_because(self):
        sid = self.lesson(self.teacher["id"], self.class_a, NOW, sad_minutes=(5,), coach_at=600)
        text = json.dumps(lesson_report.build_report(sid)).lower()
        self.assertNotIn("because", text)

    def test_weekly_overview_no_ranking(self):
        monday = lesson_report._week_start()
        start = time.mktime(monday.timetuple()) + 9 * 3600
        self.lesson(self.other["id"], self.class_b, start, engagement=80)
        self.lesson(self.teacher["id"], self.class_a, start + 3600, engagement=40)
        rows = lesson_report.weekly_overview()["rows"]
        self.assertEqual([r["class"] for r in rows], sorted(r["class"] for r in rows))   # by name, not by score
        self.assertNotIn("teacher", rows[0])


class TestPages(ReportDatabase):
    def client(self, user):
        import app as dashboard
        from core.demo import DemoEngine
        dashboard.app.config["ENGINE"] = DemoEngine(seed=0)
        dashboard.app.config["TESTING"] = True
        client = dashboard.app.test_client()
        with client.session_transaction() as s:
            s["user_id"] = user["id"]
            s["last_seen"] = time.time()
        return client

    def test_pages_open(self):
        sid = self.lesson(self.teacher["id"], self.class_a, NOW, sad_minutes=(2,), coach_at=300)
        other = self.lesson(self.other["id"], self.class_b, NOW + 3600)
        client = self.client(self.teacher)
        page = self.content(client.get("/records"))
        self.assertIn("estimated", page.lower())
        self.assertIn('id="my-weekly-link"', page)                          # teacher: own weekly summary
        self.assertNotIn('id="department-weekly-link"', page)               # teacher: no department report
        report = client.get(f"/report/{sid}")
        self.assertEqual(report.status_code, 200)
        self.assertNotIn("because", self.content(report).lower())
        self.assertEqual(client.get(f"/report/{other}").status_code, 404)    # another teacher's lesson
        self.assertIn("text/csv", client.get("/records.csv").content_type)

    def test_head_of_department_overview(self):
        admin = db.get_user_by_email(db.DEFAULT_ACCOUNTS[1]["email"])
        client = self.client(admin)
        self.assertIn('id="department-weekly-link"', self.content(client.get("/records")))
        page = self.content(client.get("/records/department-week"))
        self.assertIn('id="department-weekly"', page)
        self.assertIn("For support, not for judging teachers.", page)

    @staticmethod
    def content(response):
        """The visible page only (without window.I18N, which holds every text of the dashboard)."""
        return response.get_data(as_text=True).split("window.I18N")[0]

    def test_kurdish_and_malay_texts(self):
        from web import i18n
        for lang in ("ckb", "ms"):
            self.assertNotEqual(i18n.plain("records.for_support_not_judging", lang),
                                "For support, not for judging teachers.")
            self.assertNotEqual(i18n.translate("Slow down and give an example.", lang), "Slow down and give an example.")
            text = i18n.translate("Negative emotions (estimated) rose quickly: 10% → 30% in the last 2 minutes.", lang)
            self.assertIn("30%", text)
            self.assertNotIn("Negative emotions", text)


class TestLivePage(unittest.TestCase):
    def test_live_js_has_instant_and_f9(self):
        with open(os.path.join(config.BASE_DIR, "static", "js", "live_monitor.js"), encoding="utf-8") as f:
            js = f.read()
        for part in ("renderInstant", "renderF9", "/api/instant/mute", "report_url"):
            self.assertIn(part, js)


if __name__ == "__main__":
    unittest.main()
