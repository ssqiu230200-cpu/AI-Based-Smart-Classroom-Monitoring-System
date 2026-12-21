# Tests for teacher accounts, per-minute saving, feedback, weekly report and "no camera"
# Run from the project folder:  python -m unittest discover tests -v

import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta

import config
from app import app
from core.demo import DemoEngine
from core.engagement import EMOTIONS
from core.engine import check_camera, open_camera
from database import db
from web.history import SessionSaver
from web.reports import week_start, weekly_csv, weekly_report

FETCH = {"X-Requested-With": "fetch"}


def record(t, high, medium, low, emotion_counts):
    total = high + medium + low
    return {"time": t, "total": total, "high": high, "medium": medium, "low": low,
            "engagement_pct": 100 * (high + 0.5 * medium) / total if total else 0,
            "low_share_pct": 100 * low / total if total else 0, "emotion_counts": emotion_counts}


class DatabaseTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.real_db_path = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()
        self.admin = db.get_user_by_email("admin@smartclassroom.local")
        self.teacher = db.get_user_by_email("teacher@smartclassroom.local")
        self.other_id = db.create_user("Other Teacher", "other@school.edu", "otherpass1", "Teacher")
        self.my_class = db.list_classes(self.teacher["id"])[0]
        self.other_class = db.create_class(self.other_id, "OTH100", "Other Class", "Room 9")

    def tearDown(self):
        config.DATABASE_PATH = self.real_db_path
        self.folder.cleanup()

    def lesson(self, teacher_id, class_id, start, seconds=150, high=6, medium=2, low=2):
        """Runs a lesson through the SessionSaver (one record every 10 s keeps the tests fast;
        the averages are the same as with one record per second)."""
        saver = SessionSaver()
        saver("session_started", {"started_at": start, "class_name": "x", "demo": False,
                                  "teacher_id": teacher_id, "class_id": class_id})
        counts = {"happy": high, "neutral": medium, "sad": low}
        for second in range(0, seconds, 10):
            saver("record", {"record": record(start + second, high, medium, low, counts), "alert": None})
        saver("session_stopped", {"ended_at": start + seconds})
        return saver.session_id


class TestTeacherData(DatabaseTest):
    def test_default_teacher_has_a_class(self):
        self.assertEqual(self.my_class["course_code"], "DEMO101")

    def test_minutes_and_summary_are_saved(self):
        session_id = self.lesson(self.teacher["id"], self.my_class["id"], datetime.now().timestamp() - 300)
        minutes = db.get_minutes(session_id)
        self.assertEqual(len(minutes), 3)                                   # 150 s = 2.5 minutes
        self.assertEqual(minutes[0]["students_detected"], 10)
        self.assertEqual(json.loads(minutes[0]["emotions"])["happy"], 6)
        self.assertEqual(set(json.loads(minutes[0]["emotions"])), set(EMOTIONS))   # every label from labels.json
        summary = db.get_summary(session_id)
        self.assertAlmostEqual(summary["avg_engagement"], 70.0)            # (6 + 0.5 * 2) / 10
        self.assertEqual((summary["high_pct"], summary["medium_pct"], summary["low_pct"]), (60.0, 20.0, 20.0))
        self.assertEqual(summary["duration_minutes"], 2.5)
        self.assertEqual(summary["teacher_id"], self.teacher["id"])

    def test_only_numbers_in_new_tables(self):
        with db.connect() as connection:
            for table in ["classes", "session_minutes", "session_summary", "feedback"]:
                for column in connection.execute(f"PRAGMA table_info({table})"):
                    self.assertIn(column["type"], ("INTEGER", "REAL", "TEXT"))


class TestWeeklyReport(DatabaseTest):
    def test_weekly_numbers_add_up(self):
        monday = datetime.combine(week_start(), datetime.min.time())
        self.lesson(self.teacher["id"], self.my_class["id"], (monday + timedelta(hours=9)).timestamp(),
                    seconds=600, high=8, medium=2, low=0)                   # 90% engagement, 10 min
        self.lesson(self.teacher["id"], self.my_class["id"], (monday + timedelta(days=1, hours=9)).timestamp(),
                    seconds=1200, high=4, medium=2, low=4)                  # 50% engagement, 20 min
        row = weekly_report(teacher_id=self.teacher["id"])["rows"][0]
        self.assertEqual(row["lessons"], 2)
        self.assertEqual(row["minutes"], 30)
        self.assertAlmostEqual(row["avg_engagement"], (90 * 10 + 50 * 20) / 30, places=0)   # longer lesson counts more
        self.assertAlmostEqual(sum(row["emotions"].values()), 100, delta=0.5)
        self.assertEqual(row["by_day"][0]["engagement"], 90)
        self.assertEqual(row["by_day"][1]["engagement"], 50)
        self.assertIsNone(row["change"])                                    # nothing last week
        self.assertIn("Engagement was lower on Tuesday morning", row["sentence"])

    def test_change_vs_last_week(self):
        monday = datetime.combine(week_start(), datetime.min.time())
        self.lesson(self.teacher["id"], self.my_class["id"], (monday - timedelta(days=7, hours=-9)).timestamp(),
                    high=4, medium=2, low=4)                                # last week 50%
        self.lesson(self.teacher["id"], self.my_class["id"], (monday + timedelta(hours=9)).timestamp(),
                    high=6, medium=2, low=2)                                # this week 70%
        self.assertEqual(weekly_report(teacher_id=self.teacher["id"])["rows"][0]["change"], 20.0)

    def test_teacher_sees_only_own_classes_admin_sees_all(self):
        start = datetime.combine(week_start(), datetime.min.time()).timestamp() + 3600 * 9
        self.lesson(self.teacher["id"], self.my_class["id"], start)
        self.lesson(self.other_id, self.other_class, start + 3600)
        self.assertEqual([r["class"] for r in weekly_report(teacher_id=self.teacher["id"])["rows"]],
                         ["DEMO101 · Demo Class"])
        self.assertEqual(len(weekly_report(teacher_id=None)["rows"]), 2)

    def test_csv(self):
        start = datetime.combine(week_start(), datetime.min.time()).timestamp() + 3600 * 9
        self.lesson(self.teacher["id"], self.my_class["id"], start)
        csv = weekly_csv(weekly_report())
        self.assertTrue(csv.startswith("Teacher,Class,Lessons"))
        self.assertIn('"Demo Teacher","DEMO101 · Demo Class"', csv)


class TestPages(DatabaseTest):
    def setUp(self):
        super().setUp()
        self.engine = DemoEngine(seed=0)
        app.config["ENGINE"] = self.engine
        app.config["TESTING"] = True
        self.client = app.test_client()

    def tearDown(self):
        self.engine.stop_session()
        super().tearDown()

    def login(self, email, password, role):
        self.client.post("/logout")
        self.client.post("/login", data={"email": email, "password": password, "role": role})

    def test_feedback_is_saved_with_tips_and_status_can_change(self):
        self.login("teacher@smartclassroom.local", "tpass4821", "Teacher")
        result = self.client.post("/api/feedback", headers=FETCH, json={
            "problems": ["camera", "other"], "other_text": "Picture is upside down", "severity": "High"}).get_json()
        self.assertTrue(result["ok"])
        self.assertEqual([t["problem"] for t in result["tips"]], ["Camera not detected", "Other"])
        mine = self.client.get("/api/feedback").get_json()["mine"]
        self.assertEqual(mine[0]["status"], "New")
        self.assertNotIn("all", self.client.get("/api/feedback").get_json())          # teachers: own only
        # Teacher cannot change the status; head of department can
        self.assertEqual(self.client.post(f"/api/feedback/{mine[0]['id']}/status", headers=FETCH,
                                          json={"status": "Fixed"}).status_code, 403)
        self.login("admin@smartclassroom.local", "apass4821", "Administrator")
        self.assertTrue(self.client.post(f"/api/feedback/{mine[0]['id']}/status", headers=FETCH,
                                         json={"status": "Fixed"}).get_json()["ok"])
        self.assertEqual(self.client.get("/api/feedback").get_json()["all"][0]["status"], "Fixed")

    def test_feedback_needs_a_problem_and_other_text(self):
        self.login("teacher@smartclassroom.local", "tpass4821", "Teacher")
        self.assertEqual(self.client.post("/api/feedback", headers=FETCH, json={"problems": []}).status_code, 400)
        self.assertEqual(self.client.post("/api/feedback", headers=FETCH,
                                          json={"problems": ["other"], "other_text": ""}).status_code, 400)

    def test_teacher_cannot_see_other_teachers_lessons(self):
        mine = self.lesson(self.teacher["id"], self.my_class["id"], datetime.now().timestamp() - 600)
        other = self.lesson(self.other_id, self.other_class, datetime.now().timestamp() - 300)
        self.login("teacher@smartclassroom.local", "tpass4821", "Teacher")
        data = self.client.get("/api/alerts").get_json()
        self.assertEqual([s["id"] for s in data["sessions"]], [mine])
        self.assertIsNone(self.client.get(f"/api/alerts?session={other}").get_json()["session"])
        self.login("admin@smartclassroom.local", "apass4821", "Administrator")
        self.assertEqual(len(self.client.get("/api/alerts").get_json()["sessions"]), 2)

    def test_start_session_needs_own_class(self):
        self.login("teacher@smartclassroom.local", "tpass4821", "Teacher")
        refused = self.client.post("/api/session/start", headers=FETCH, json={"class_id": self.other_class})
        self.assertEqual(refused.status_code, 400)
        started = self.client.post("/api/session/start", headers=FETCH, json={"class_id": self.my_class["id"]})
        self.assertTrue(started.get_json()["running"])
        self.assertEqual(self.engine.session_meta["class_id"], self.my_class["id"])

    def test_manage_is_admin_only(self):
        self.login("teacher@smartclassroom.local", "tpass4821", "Teacher")
        self.assertEqual(self.client.get("/manage").status_code, 403)
        self.assertEqual(self.client.post("/api/users", headers=FETCH, json={}).status_code, 403)
        self.login("admin@smartclassroom.local", "apass4821", "Administrator")
        self.assertEqual(self.client.get("/manage").status_code, 200)
        added = self.client.post("/api/users", headers=FETCH, json={
            "name": "New Teacher", "email": "new@school.edu", "password": "newpass12", "role": "Teacher"}).get_json()
        self.assertTrue(added["ok"])
        new_id = db.get_user_by_email("new@school.edu")["id"]
        self.assertTrue(self.client.post("/api/classes", headers=FETCH, json={
            "teacher_id": new_id, "course_code": "NEW1", "course_name": "New", "room": "R1"}).get_json()["ok"])
        self.assertEqual(len(db.list_classes(new_id)), 1)

    def test_weekly_report_pages(self):
        self.login("teacher@smartclassroom.local", "tpass4821", "Teacher")
        self.assertEqual(self.client.get("/api/reports/weekly").status_code, 200)
        csv = self.client.get("/reports/weekly.csv")
        self.assertEqual(csv.mimetype, "text/csv")
        self.assertIn(b"Weekly report", self.client.get("/reports/weekly/print").data)

    def test_switch_to_demo_mode(self):
        self.login("teacher@smartclassroom.local", "tpass4821", "Teacher")
        self.assertTrue(self.client.post("/api/camera/source", headers=FETCH, json={"source": "demo"}).get_json()["ok"])
        self.assertEqual(db.get_settings()["camera_source"], "demo")


class TestNoCamera(unittest.TestCase):
    def test_missing_camera_or_video_does_not_crash(self):
        camera = open_camera("test_videos/this_file_does_not_exist.mp4")
        self.assertFalse(camera.isOpened())
        camera.release()
        ok, message = check_camera("test_videos/this_file_does_not_exist.mp4")
        self.assertFalse(ok)
        self.assertIn("not found", message)


if __name__ == "__main__":
    unittest.main()
