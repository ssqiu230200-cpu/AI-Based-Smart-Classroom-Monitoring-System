# Tests for the final plan Step 8: proof with real use
#  real-class check (observer vs alerts), SUS questionnaire, ethics ("Students were informed")
# Run from the project folder:  python -m unittest discover tests -v

import os
import tempfile
import time
import unittest

import config
from app import app
from core.demo import DemoEngine
from database import db
from web.evaluation import SUS_QUESTIONS, compare, episodes, parse_minutes, sus_grade, sus_score
from web.history import SessionSaver

FETCH = {"X-Requested-With": "fetch"}


class TestSus(unittest.TestCase):
    def test_scores(self):
        self.assertEqual(len(SUS_QUESTIONS), 10)
        self.assertEqual(sus_score([3] * 10), 50)
        self.assertEqual(sus_score([5, 1] * 5), 100)          # agree with positive, disagree with negative
        self.assertEqual(sus_score([1, 5] * 5), 0)
        self.assertEqual(sus_score([4, 2, 4, 2, 4, 2, 4, 2, 4, 2]), 75)
        self.assertEqual((sus_grade(90), sus_grade(75), sus_grade(60), sus_grade(40)),
                         ("Excellent", "Good", "OK", "Poor"))

    def test_wrong_answers_are_refused(self):
        for answers in ([3] * 9, [3] * 9 + [6], [0] + [3] * 9):
            with self.assertRaises(ValueError):
                sus_score(answers)


class TestRealClassCheck(unittest.TestCase):
    def test_parse_minutes(self):
        self.assertEqual(parse_minutes("5, 12-14, 30", 50), [5, 12, 13, 14, 30])
        self.assertEqual(parse_minutes("", 50), [])
        for bad in ("12-", "abc", "60", "14-12"):
            with self.assertRaises(ValueError):
                parse_minutes(bad, 50)

    def test_episodes(self):
        self.assertEqual(episodes([3, 4, 5, 9]), [(3, 5), (9, 9)])

    def test_matches_missed_and_false_alerts(self):
        observed = parse_minutes("12-15, 31, 40-42", 50)
        result = compare(observed, [(13, 16), (25, 26)], tolerance=1)
        self.assertEqual((result["observed_episodes"], result["alerts"]), (3, 2))
        self.assertEqual((result["matches"], result["missed"], result["false_alerts"]), (1, 2, 1))
        self.assertEqual((result["caught_pct"], result["correct_alerts_pct"]), (33.3, 50.0))

    def test_one_minute_tolerance(self):
        self.assertEqual(compare([31], [(32, 33)], tolerance=1)["matches"], 1)
        self.assertEqual(compare([31], [(33, 34)], tolerance=1)["matches"], 0)

    def test_nothing_observed_and_no_alerts(self):
        result = compare([], [])
        self.assertEqual((result["matches"], result["caught_pct"], result["correct_alerts_pct"]), (0, None, None))


class TestEvaluationApp(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()
        self.engine = DemoEngine(seed=0)
        self.engine.listener = app.config["SAVER"] = SessionSaver()
        app.config["ENGINE"] = self.engine
        app.config["TESTING"] = True
        self.client = app.test_client()
        self.client.post("/login", data={"email": "teacher@smartclassroom.local",
                                         "password": "tpass4821", "role": "Teacher"})
        self.teacher = db.get_user_by_email(db.DEFAULT_ACCOUNTS[0]["email"])

    def tearDown(self):
        self.engine.stop_session()
        app.config.pop("SAVER", None)
        config.DATABASE_PATH = self.saved
        self.folder.cleanup()

    def finished_lesson(self):
        """A 30-minute lesson of this teacher with one alert in minutes 13-16."""
        saver = SessionSaver()
        start = time.time() - 1800
        saver("session_started", {"started_at": start, "class_name": "C", "demo": False,
                                  "teacher_id": self.teacher["id"],
                                  "class_id": db.list_classes(self.teacher["id"])[0]["id"]})
        saver("alert_resolved", {"number": 1, "started_at": start + 13 * 60, "fired_at": start + 14 * 60,
                                 "ended_at": start + 16 * 60 + 30, "peak_low_pct": 33, "peak_at": start + 900,
                                 "not_participating": 8, "total": 24, "main_emotion": "sad"})
        saver("session_stopped", {"ended_at": start + 1800})
        return saver.session_id

    def test_pages(self):
        self.assertIn(b"SUS questionnaire", self.client.get("/evaluation").data)
        self.assertIn(b"No images or videos are saved", self.client.get("/evaluation/notice").data)
        printed = self.client.get("/evaluation/sus/print").data.decode()
        self.assertTrue(all(q in printed for q in SUS_QUESTIONS))
        self.assertIn('id="students-informed"', self.client.get("/settings").data.decode())

    def test_real_check_compare_and_save(self):
        session_id = self.finished_lesson()
        data = self.client.get("/api/evaluation").get_json()
        self.assertEqual([s["id"] for s in data["sessions"]], [session_id])
        answer = self.client.post("/api/evaluation/real-check", headers=FETCH,
                                  json={"session_id": session_id, "observed": "12-15, 25", "save": True}).get_json()
        self.assertEqual((answer["result"]["matches"], answer["result"]["missed"], answer["result"]["false_alerts"]),
                         (1, 1, 0))
        checks = self.client.get("/api/evaluation").get_json()["checks"]
        self.assertEqual(checks[0]["observed"], "12,13,14,15,25")
        self.assertIn(b"False alerts", self.client.get("/evaluation/real_class.csv").data)

    def test_real_check_refuses_bad_input(self):
        session_id = self.finished_lesson()
        bad = self.client.post("/api/evaluation/real-check", headers=FETCH,
                               json={"session_id": session_id, "observed": "99"})
        self.assertEqual(bad.status_code, 400)
        other = self.client.post("/api/evaluation/real-check", headers=FETCH, json={"session_id": 999, "observed": "1"})
        self.assertEqual(other.status_code, 400)

    def test_sus_save_and_average(self):
        ok = self.client.post("/api/evaluation/sus", headers=FETCH,
                              json={"participant": "L1", "role": "Lecturer", "answers": [4, 2] * 5}).get_json()
        self.assertEqual((ok["score"], ok["grade"]), (75, "Good"))
        self.client.post("/api/evaluation/sus", headers=FETCH,
                         json={"participant": "L2", "role": "Lecturer", "answers": [5, 1] * 5})
        data = self.client.get("/api/evaluation").get_json()
        self.assertEqual(data["sus_average"], 87.5)
        self.assertEqual(self.client.post("/api/evaluation/sus", headers=FETCH,
                                          json={"answers": [3] * 9}).status_code, 400)
        self.assertIn(b"SUS score", self.client.get("/evaluation/sus.csv").data)

    def test_real_lesson_needs_students_informed(self):
        self.engine.is_demo = False                     # behave like the real camera engine
        refused = self.client.post("/api/session/start", headers=FETCH, json={})
        self.assertEqual(refused.status_code, 400)
        self.assertIn("inform the students", refused.get_json()["message"])
        self.assertFalse(self.engine.running)

        db.save_settings({**db.get_settings(), "students_informed": True})
        self.assertEqual(self.client.post("/api/session/start", headers=FETCH, json={}).status_code, 200)
        self.assertEqual(db.get_session(app.config["SAVER"].session_id)["students_informed"], 1)

    def test_demo_does_not_need_it(self):
        self.assertEqual(self.client.post("/api/session/start", headers=FETCH, json={}).status_code, 200)


if __name__ == "__main__":
    unittest.main()
