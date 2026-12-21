# Tests for Step 7: saving sessions/alerts (numbers only) and the Alerts page numbers
# Run from the project folder:  python -m unittest discover tests -v

import os
import tempfile
import time
import unittest

import config
from app import app
from core.demo import DemoEngine
from database import db
import json

from web.history import SessionSaver, alerts_report, emotion_points

FETCH = {"X-Requested-With": "fetch"}


def record(t, high, medium, low):
    """One second: High = happy faces, Medium = neutral faces, Low = sad faces."""
    total = high + medium + low
    return {"time": t, "total": total, "high": high, "medium": medium, "low": low,
            "engagement_pct": 100 * (high + 0.5 * medium) / total if total else 0,
            "low_share_pct": 100 * low / total if total else 0,
            "emotion_counts": {"happy": high, "neutral": medium, "sad": low}}


def alert(number, started, ended, peak, low, total, emotion):
    return {"number": number, "started_at": started, "fired_at": started + 30, "ended_at": ended,
            "peak_low_pct": peak, "peak_at": started + 40, "not_participating": low, "total": total,
            "main_emotion": emotion}


class DatabaseTestCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.real_db_path = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()

    def tearDown(self):
        config.DATABASE_PATH = self.real_db_path
        self.folder.cleanup()


class TestSessionSaver(DatabaseTestCase):
    def test_saves_a_whole_lesson(self):
        saver = SessionSaver()
        start = 1_000_000.0
        saver("session_started", {"started_at": start, "class_name": "Class 1", "demo": False})
        for second in range(60):
            low = 8 if 20 <= second < 50 else 2
            saver("record", {"record": record(start + second, 10, 6, low), "alert": None})
        saver("record", {"record": record(start + 55, 10, 6, 8),
                         "alert": alert(1, start + 20, None, 33.3, 8, 24, "sad")})
        saver("alert_resolved", alert(1, start + 20, start + 50, 33.3, 8, 24, "sad"))
        saver("session_stopped", {"ended_at": start + 60})

        session = db.get_session(saver.session_id)
        self.assertEqual(session["ended_at"], start + 60)
        self.assertEqual(len(db.get_records(saver.session_id)), 61)
        alerts = db.get_alerts(saver.session_id)
        self.assertEqual(len(alerts), 1)                       # updated, not duplicated
        self.assertEqual(alerts[0]["ended_at"], start + 50)
        self.assertEqual(alerts[0]["main_emotion"], "sad")

    def test_events_before_a_session_are_ignored(self):
        SessionSaver()("record", {"record": record(1.0, 1, 1, 1), "alert": None})
        self.assertEqual(db.list_sessions(), [])

    def test_only_numbers_are_saved(self):
        # Every column of every table must be a number or short text (no images / blobs)
        with db.connect() as connection:
            for table in ["sessions", "records", "alerts"]:
                for column in connection.execute(f"PRAGMA table_info({table})"):
                    self.assertIn(column["type"], ("INTEGER", "REAL", "TEXT"))

    def test_unfinished_session_is_closed_on_restart(self):
        saver = SessionSaver()
        saver("session_started", {"started_at": 100.0, "class_name": "C", "demo": True})
        saver("record", {"record": record(160.0, 1, 1, 2), "alert": alert(1, 120.0, None, 50, 2, 4, "angry")})
        db.init_db()                                           # like starting the app again
        self.assertEqual(db.get_session(saver.session_id)["ended_at"], 160.0)
        self.assertEqual(db.get_alerts(saver.session_id)[0]["ended_at"], 160.0)


class TestAlertsReport(DatabaseTestCase):
    def make_session(self):
        # A 10-minute lesson that started 10 minutes ago (one record every 5 s keeps the test fast)
        saver = SessionSaver()
        start = time.time() - 600
        saver("session_started", {"started_at": start, "class_name": "Class 1", "demo": False})
        for second in range(0, 600, 5):
            low = 8 if 100 <= second < 230 else 3
            saver("record", {"record": record(start + second, 10, 6, low), "alert": None})
        saver("alert_resolved", alert(1, start + 100, start + 230, 33.3, 8, 24, "sad"))
        saver("record", {"record": record(start + 600, 9, 6, 9), "alert": alert(2, start + 560, None, 37.5, 9, 24, "angry")})
        return saver.session_id

    def test_kpis(self):
        session_id = self.make_session()
        report = alerts_report(session_id, threshold=25, running_session_id=session_id)
        k = report["kpis"]
        self.assertEqual((k["alerts"], k["active"], k["resolved"]), (2, 1, 1))
        self.assertAlmostEqual(k["highest"]["pct"], 37.5)
        self.assertEqual((k["highest"]["not_participating"], k["highest"]["total"]), (9, 24))
        self.assertEqual(k["longest"]["main_emotion"], "sad")
        self.assertEqual(k["longest"]["seconds"], 130)
        self.assertTrue(report["session"]["running"])

    def test_table_rows(self):
        rows = alerts_report(self.make_session(), threshold=25)["alerts"]
        self.assertEqual([r["status"] for r in rows], ["Resolved", "Active"])
        self.assertEqual(rows[0]["duration_s"], 130)
        self.assertTrue(rows[1]["ongoing"])

    def test_chart_shows_all_emotions_with_at_most_about_60_points(self):
        report = alerts_report(self.make_session(), threshold=25)
        points = report["points"]
        self.assertLessEqual(len(points), 61)
        self.assertGreater(len(points), 20)
        self.assertEqual(set(points[0]["shares"]), set(report["emotions"]))     # every emotion of the model
        for p in points:
            self.assertAlmostEqual(sum(p["shares"].values()), 100, delta=0.5)   # shares of all faces
        self.assertTrue(any(p["shares"]["sad"] > 25 for p in points))           # the low period
        self.assertTrue(any(p["shares"]["sad"] < 25 for p in points))
        self.assertEqual(len(report["periods"]), 2)                             # orange alert areas

    def test_seconds_without_students_are_left_out_of_the_chart(self):
        rows = [record(float(t), 0, 0, 0) for t in range(30)] + [record(30.0, 1, 0, 1)]
        for row in rows:
            row["emotions"] = json.dumps(row["emotion_counts"])                 # as saved in the database
        points = emotion_points(rows)
        self.assertEqual(len(points), 1)
        self.assertEqual((points[0]["shares"]["happy"], points[0]["shares"]["sad"]), (50.0, 50.0))

    def test_newest_session_is_default(self):
        self.make_session()
        newest = self.make_session()
        report = alerts_report(None, threshold=25)
        self.assertEqual(report["session"]["id"], newest)
        self.assertEqual(len(report["sessions"]), 2)

    def test_no_sessions_yet(self):
        report = alerts_report(None, threshold=25)
        self.assertIsNone(report["session"])
        self.assertEqual(report["alerts"], [])


class TestAlertsPage(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        # Demo lessons are only saved and shown in the demo database, so run this test in demo-database mode
        self.real_demo_path = config.DEMO_DATABASE_PATH
        config.DEMO_DATABASE_PATH = config.DATABASE_PATH
        self.engine = DemoEngine(seed=0)
        self.engine.listener = app.config["SAVER"] = SessionSaver()
        app.config["ENGINE"] = self.engine
        app.config["TESTING"] = True
        self.client = app.test_client()

    def tearDown(self):
        self.engine.stop_session()
        app.config.pop("SAVER", None)
        config.DEMO_DATABASE_PATH = self.real_demo_path
        super().tearDown()

    def login(self):
        self.client.post("/login", data={"email": "teacher@smartclassroom.local",
                                         "password": "tpass4821", "role": "Teacher"})

    def test_needs_login(self):
        self.assertEqual(self.client.get("/api/alerts").status_code, 401)
        self.assertEqual(self.client.get("/alerts").status_code, 302)

    def test_page_loads(self):
        self.login()
        page = self.client.get("/alerts")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"ALERTS", page.data)
        self.assertIn(b"What can I do?", page.data)

    def test_live_session_is_saved_and_shown(self):
        self.login()
        self.client.post("/api/session/start", headers=FETCH)
        time.sleep(2.5)
        data = self.client.get("/api/alerts").get_json()
        self.assertTrue(data["session"]["running"])
        self.assertGreaterEqual(len(db.get_records(data["session"]["id"])), 2)
        self.assertIn("live", data)
        self.client.post("/api/session/stop", headers=FETCH)
        data = self.client.get(f"/api/alerts?session={data['session']['id']}").get_json()
        self.assertFalse(data["session"]["running"])
        self.assertIsNotNone(db.get_session(data["session"]["id"])["ended_at"])


if __name__ == "__main__":
    unittest.main()
