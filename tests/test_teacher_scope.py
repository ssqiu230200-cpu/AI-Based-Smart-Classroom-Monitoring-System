# Job 2 (2026-11-23): each teacher sees ONLY their own classes and lessons (Live Monitor class list, Records,
# lesson reports, Review captures, Alerts); the administrator sees all. Records must show the SAME numbers
# (captures, accepted cases, negative-emotion moments) as the lesson report and Review captures.
# Two mismatches were found and fixed:
#   1. a lesson that ended because the app was closed had no summary -> missing from Records / no report, but its
#      captures were on Review captures (db.add_missing_summaries)
#   2. Yes + "Delete now" -> status deleted_on_request -> Records / report counted 0 accepted, Evaluation 1
#      (capture_store.ACCEPTED_SQL everywhere)
# Run from the project folder:  python -m unittest tests.test_teacher_scope -v

import time
import unittest
from unittest import mock

import config
from app import app
from core.demo import DemoEngine
from tests.test_capture_database import FETCH, HEAD, TEACHER, DatabaseTestCase
from tests.test_capture_review import JPEG
from web import capture_store, lesson_report
from database import db
from web.security import login_limiter

SECOND = {"email": "second.teacher@uni.edu", "password": "second-pass-1", "role": "Teacher"}
EMOTIONS = ("angry", "disgust", "fear", "happy", "neutral", "sad", "surprise")


def fill_lesson(lesson, start, minutes=4, sad_minutes=(1, 2)):
    """Per-second records + per-minute rows; the sad minutes are negative-emotion moments (numbers only)."""
    for m in range(minutes):
        sad = m in sad_minutes
        emotions = {"sad": 6, "neutral": 4} if sad else {"happy": 6, "neutral": 4}
        for s in range(0, 60, 10):
            db.add_record(lesson, {"time": start + m * 60 + s, "total": 10, "high": 0 if sad else 6, "medium": 4,
                                   "low": 6 if sad else 0, "engagement_pct": 20 if sad else 80,
                                   "low_share_pct": 60 if sad else 0, "emotion_counts": emotions})
        db.add_minute(lesson, {"time": start + m * 60, "students_detected": 10, "high_count": 0 if sad else 6,
                               "medium_count": 4, "low_count": 6 if sad else 0, "low_share": 60 if sad else 0,
                               "engagement_pct": 20 if sad else 80,
                               "emotions": {e: emotions.get(e, 0) for e in EMOTIONS}})


class TestTwoTeachers(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(config, "CAPTURE_CRITICAL", True)
        patch.start()
        self.addCleanup(patch.stop)
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        login_limiter.failures.clear()
        self.a = self.teacher
        self.a_class = db.create_class(self.a["id"], "IT101", "Programming")
        b_id = db.create_user("Second Teacher", SECOND["email"], SECOND["password"], "Teacher")
        self.b = db.get_user(b_id)
        self.b_class = db.create_class(b_id, "IT202", "Networks")
        start = time.time() - 3600
        # teacher A: a normal lesson (Stop pressed -> summary) with 2 captures: one Yes, one Yes + Delete now
        self.a_lesson = db.start_session(start, "IT101", False, self.a["id"], self.a_class, True)
        fill_lesson(self.a_lesson, start)
        c1 = capture_store.add_capture(self.a_lesson, self.a_class, self.a["id"], "S01", "sad", 0.8, 2, JPEG, 7)
        c2 = capture_store.add_capture(self.a_lesson, self.a_class, self.a["id"], "S02", "sad", 0.9, 3, JPEG, 7)
        for c in (c1, c2):
            capture_store.set_review(c, "accepted", self.a["id"])
        capture_store.delete_image(c2, "deleted_on_request")
        db.end_session(self.a_lesson, start + 240)
        with db.connect() as connection:
            db.add_missing_summaries(connection)            # same sums as at Stop
        # teacher B: the app was CLOSED during the lesson (no Stop, no summary) - with 1 capture
        start_b = time.time() - 1800
        self.b_lesson = db.start_session(start_b, "IT202", False, b_id, self.b_class, True)
        fill_lesson(self.b_lesson, start_b, sad_minutes=(0,))
        self.b_capture = capture_store.add_capture(self.b_lesson, self.b_class, b_id, "S04", "fear", 0.9, 3, JPEG, 7)
        db.init_db()                                        # next start: closes the lesson + adds its summary

    def client(self, account):
        client = app.test_client()
        client.post("/login", data=account)
        client.post("/review", data={"password": account["password"]})
        return client

    def test_each_teacher_sees_only_own_classes_and_lessons(self):
        a, b = self.client(TEACHER), self.client(SECOND)
        self.assertEqual({c["label"].split(" ")[0] for c in a.get("/api/classes").get_json()} & {"IT202"}, set())
        self.assertIn("IT202", str(b.get("/api/classes").get_json()))
        records_a = a.get("/records").data.decode()
        self.assertIn("IT101", records_a)
        self.assertNotIn("IT202", records_a)
        self.assertEqual(a.get(f"/report/{self.b_lesson}").status_code, 404)
        self.assertEqual(b.get(f"/report/{self.a_lesson}").status_code, 404)
        self.assertEqual(b.get(f"/report/{self.b_lesson}").status_code, 200)
        review_a = a.get("/review").data.decode()
        self.assertNotIn(f'data-id="{self.b_capture}"', review_a)
        self.assertIn(f'data-id="{self.b_capture}"', b.get("/review").data.decode())
        alerts = a.get(f"/api/alerts?session={self.b_lesson}", headers=FETCH).get_json()
        self.assertNotEqual((alerts.get("session") or {}).get("id"), self.b_lesson)
        # the administrator sees every class and lesson
        head = self.client(HEAD)
        records = head.get("/records").data.decode()
        self.assertIn("IT101", records)
        self.assertIn("IT202", records)
        self.assertEqual(head.get(f"/report/{self.b_lesson}").status_code, 200)

    def test_records_match_the_report_and_review(self):
        for teacher, lesson in ((self.a, self.a_lesson), (self.b, self.b_lesson)):
            row = next(r for r in lesson_report.lesson_rows(teacher["id"]) if r["id"] == lesson)
            report = lesson_report.build_report(lesson, teacher["id"])
            self.assertIsNotNone(report, "lesson report missing")
            self.assertEqual(row["captures"], len(report["captures"]))
            self.assertEqual(row["accepted"], report["accepted"])
            self.assertEqual(row["negative_moments"], len(report["moments"]))
            review = capture_store.count_by_status(lesson_id=lesson)
            self.assertEqual(row["captures"], sum(review.values()))
            self.assertEqual(row["accepted"], review["accepted"])
            stats = capture_store.review_stats(lesson_ids=[lesson])["overall"]
            self.assertEqual(row["accepted"], stats["accepted"])
        a_row = next(r for r in lesson_report.lesson_rows(self.a["id"]) if r["id"] == self.a_lesson)
        self.assertEqual((a_row["captures"], a_row["accepted"], a_row["negative_moments"]), (2, 2, 1))

    def test_lesson_closed_by_the_app_is_in_records(self):
        rows = lesson_report.lesson_rows(self.b["id"])
        self.assertEqual([r["id"] for r in rows], [self.b_lesson])
        self.assertEqual(rows[0]["class"], "IT202 · Networks")
        self.assertEqual(rows[0]["captures"], 1)


if __name__ == "__main__":
    unittest.main()
