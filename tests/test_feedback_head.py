# Tests for the head of department's feedback tools (Settings & Help, bottom):
#  - orange badge with the number of NEW feedback reports (sidebar + phone tab bar)
#  - reply to the teacher: the teacher sees it under the report in "My reports"
#  - New / Seen / Fixed count cards above the table (also the filter)
# Run from the project folder:  python -m unittest tests.test_feedback_head -v

import os
import tempfile
import unittest

import config
from app import app
from core.demo import DemoEngine
from database import db
from web.security import login_limiter

TEACHER = {"email": "teacher@smartclassroom.local", "password": "tpass4821", "role": "Teacher"}
HEAD = {"email": "admin@smartclassroom.local", "password": "apass4821", "role": "Administrator"}
VIEWER = {"email": "supervisor@uni.edu", "password": "viewer-pass-1", "role": "Viewer"}
FETCH = {"X-Requested-With": "fetch"}
REPORT = {"problems": ["camera"], "severity": "Medium", "details": "The camera is black"}


class FeedbackTestCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()
        db.create_user("Supervisor", VIEWER["email"], VIEWER["password"], "Viewer")
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        login_limiter.failures.clear()
        self.teacher = self.client(TEACHER)
        self.head = self.client(HEAD)
        self.teacher.post("/api/feedback", headers=FETCH, json=REPORT)
        self.report_id = self.head.get("/api/feedback").get_json()["all"][0]["id"]

    def tearDown(self):
        config.DATABASE_PATH = self.saved
        self.folder.cleanup()

    @staticmethod
    def client(account):
        client = app.test_client()
        client.post("/login", data=account)
        return client


class TestBadge(FeedbackTestCase):
    def test_head_sees_the_number_of_new_reports(self):
        page = self.head.get("/live").data.decode()
        self.assertIn('id="feedback-badge" title="New feedback from teachers"\n              >1</span>', page)

    def test_teachers_have_no_badge(self):
        self.assertNotIn('id="feedback-badge"', self.teacher.get("/live").data.decode())

    def test_badge_goes_when_the_report_is_seen(self):
        answer = self.head.post(f"/api/feedback/{self.report_id}/status", headers=FETCH, json={"status": "Seen"})
        self.assertEqual(answer.get_json()["counts"], {"New": 0, "Seen": 1, "Fixed": 0})
        self.assertIn('id="feedback-badge" title="New feedback from teachers"\n              hidden>0</span>',
                      self.head.get("/live").data.decode())


class TestReply(FeedbackTestCase):
    def test_teacher_sees_the_reply(self):
        answer = self.head.post(f"/api/feedback/{self.report_id}/reply", headers=FETCH,
                                json={"reply": "  New camera ordered  "})
        self.assertEqual(answer.get_json(), {"ok": True, "message": "Reply saved."})
        self.assertEqual(self.teacher.get("/api/feedback").get_json()["mine"][0]["reply"], "New camera ordered")

    def test_too_long_reply_is_refused(self):
        answer = self.head.post(f"/api/feedback/{self.report_id}/reply", headers=FETCH, json={"reply": "x" * 301})
        self.assertEqual(answer.status_code, 400)
        self.assertEqual(self.teacher.get("/api/feedback").get_json()["mine"][0]["reply"], "")

    def test_only_the_head_of_department_can_reply(self):
        for account in (TEACHER, VIEWER):
            answer = self.client(account).post(f"/api/feedback/{self.report_id}/reply", headers=FETCH,
                                               json={"reply": "hello"})
            self.assertEqual(answer.status_code, 403, account["role"])
        self.assertEqual(self.head.post("/api/feedback/9999/reply", headers=FETCH, json={"reply": "x"}).status_code, 404)

    def test_empty_reply_removes_it(self):
        self.head.post(f"/api/feedback/{self.report_id}/reply", headers=FETCH, json={"reply": "Soon"})
        self.head.post(f"/api/feedback/{self.report_id}/reply", headers=FETCH, json={"reply": ""})
        self.assertEqual(self.teacher.get("/api/feedback").get_json()["mine"][0]["reply"], "")


class TestCountCards(FeedbackTestCase):
    def test_counts_and_cards(self):
        self.teacher.post("/api/feedback", headers=FETCH, json=REPORT)
        self.head.post(f"/api/feedback/{self.report_id}/status", headers=FETCH, json={"status": "Fixed"})
        self.assertEqual(self.head.get("/api/feedback").get_json()["counts"], {"New": 1, "Seen": 0, "Fixed": 1})
        self.assertNotIn("counts", self.teacher.get("/api/feedback").get_json())     # teachers: own reports only
        page = self.head.get("/settings").data.decode()
        for status in ("all", "New", "Seen", "Fixed"):
            self.assertIn(f'data-status="{status}"', page)
        self.assertIn("Reply to the teacher", page)

    def test_old_database_gets_the_reply_column(self):
        with db.connect() as connection:
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(feedback)")}
        self.assertTrue({"reply", "replied_at"} <= columns)


if __name__ == "__main__":
    unittest.main()
