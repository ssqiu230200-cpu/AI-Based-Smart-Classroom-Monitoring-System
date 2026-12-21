# Tests for Step 6 of "Critical emotion capture": the reports count only accepted cases.
#  - feature off: Alerts page, weekly report (page, CSV, PDF) exactly as before
#  - feature on: an alert the lecturer rejected is not counted (Alerts page KPIs, lesson list, weekly report)
#  - "Accepted cases" per class in the weekly report (page, CSV, PDF) - numbers only, never a photo
#  - the box: captured / reviewed / accepted / rejected / not reviewed + lecturer-confirmed precision
# Run from the project folder:  python -m unittest tests.test_capture_reports -v

import time
import unittest
from unittest import mock

import config
from app import app
from core.demo import DemoEngine
from tests.test_capture_database import HEAD, TEACHER, DatabaseTestCase
from web import capture_store
from database import db
from web.security import login_limiter


class ReportTestCase(DatabaseTestCase):
    """One finished lesson with 2 alerts: alert 1 -> its capture answered No (rejected by lecturer),
    alert 2 -> its capture answered Yes (confirmed), and one capture not answered yet."""

    def setUp(self):
        super().setUp()
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        login_limiter.failures.clear()
        start = time.time() - 3600
        for number in (1, 2):
            db.save_alert(self.lesson, {"number": number, "started_at": start + number * 600,
                                        "fired_at": start + number * 600 + 60, "ended_at": start + number * 600 + 300,
                                        "peak_low_pct": 40.0, "peak_at": start + number * 600 + 100,
                                        "not_participating": 4, "total": 10, "main_emotion": "sad"})
        db.end_session(self.lesson, start + 3000)
        db.save_summary(self.lesson, {"teacher_id": self.teacher["id"], "class_id": 1, "started_at": time.time() - 60,
                                      "duration_minutes": 50, "avg_students": 10, "avg_engagement": 55,
                                      "high_pct": 30, "medium_pct": 40, "low_pct": 30,
                                      "emotion_totals": {"sad": 10, "happy": 20}, "alerts_count": 2,
                                      "longest_low_period": 240})
        rejected = self.capture(anon_id="S01", alert_number=1)
        confirmed = self.capture(anon_id="S02", alert_number=2)
        self.capture(anon_id="S03")                                       # not reviewed
        capture_store.set_review(rejected, "rejected", self.teacher["id"])
        capture_store.delete_image(rejected, "rejected")
        capture_store.set_review(confirmed, "accepted", self.teacher["id"])

    def client(self, account=TEACHER):
        client = app.test_client()
        client.post("/login", data=account)
        return client


class TestFeatureOff(ReportTestCase):
    def test_everything_as_before(self):
        teacher = self.client()
        alerts = teacher.get(f"/api/alerts?session={self.lesson}").get_json()
        self.assertEqual(alerts["kpis"]["alerts"], 2)
        self.assertNotIn("capture", alerts)
        self.assertNotIn("rejected_by_lecturer", alerts["kpis"])
        self.assertNotIn("lecturer", alerts["alerts"][0])
        weekly = teacher.get("/api/reports/weekly").get_json()
        self.assertEqual(weekly["rows"][0]["alerts"], 2)
        self.assertNotIn("capture", weekly)
        self.assertNotIn("accepted_cases", weekly["rows"][0])
        self.assertNotIn("Accepted cases", teacher.get("/reports/weekly.csv").data.decode())
        self.assertNotIn("Lecturer review", teacher.get("/reports/weekly/print").data.decode())
        self.assertNotIn('id="capture-box"', teacher.get("/alerts").data.decode())


@mock.patch.object(config, "CAPTURE_CRITICAL", True)
class TestFeatureOn(ReportTestCase):
    def test_alerts_page_counts_only_what_the_lecturer_did_not_reject(self):
        teacher = self.client()
        data = teacher.get(f"/api/alerts?session={self.lesson}").get_json()
        self.assertEqual(data["kpis"]["alerts"], 1)
        self.assertEqual(data["kpis"]["rejected_by_lecturer"], 1)
        self.assertEqual([a["lecturer"] for a in data["alerts"]], ["rejected", "confirmed"])
        self.assertIn("· 1 alert", data["sessions"][0]["label"])                 # the lesson list too
        self.assertEqual(data["capture"]["overall"], {"captured": 3, "reviewed": 2, "accepted": 1, "rejected": 1,
                                                      "not_reviewed": 1, "precision": 50, "false_rate": 50})
        self.assertIn('id="capture-box"', teacher.get("/alerts").data.decode())

    def test_weekly_report_page_and_head_of_department(self):
        for account in (TEACHER, HEAD):
            weekly = self.client(account).get("/api/reports/weekly").get_json()
            row = weekly["rows"][0]
            self.assertEqual((row["alerts"], row["accepted_cases"]), (1, 1), account["role"])
            self.assertEqual(weekly["capture"]["overall"]["precision"], 50)
            self.assertEqual(weekly["capture"]["per_emotion"]["sad"]["precision"], 50)

    def test_csv_and_pdf_numbers_only(self):
        teacher = self.client()
        csv = teacher.get("/reports/weekly.csv").data.decode()
        header, first = csv.splitlines()[:2]
        self.assertTrue(header.endswith("Accepted cases"))
        self.assertTrue(first.endswith('"1"'))
        self.assertEqual(first.split('","')[6], "1")                         # alerts: the rejected one is gone
        printed = teacher.get("/reports/weekly/print").data.decode()
        self.assertIn("Lecturer review", printed)
        self.assertIn("accepted 1", printed)
        for text in (csv, printed):
            self.assertNotIn("<img", text)
            self.assertNotIn("/captures/", text)
            self.assertNotIn("image_enc", text)

    def test_nothing_reviewed_yet_counts_like_before(self):
        other = db.start_session(time.time(), "x", False, self.teacher["id"], 1, True)
        self.capture(anon_id="S04", alert_number=1)                         # lesson 1, unanswered
        capture_store.add_capture(other, 1, self.teacher["id"], "S05", "fear", 0.8, 2, b"x" * 50, 7, alert_number=1)
        self.assertEqual(capture_store.alert_reviews(other), {})            # unanswered: the alert still counts


if __name__ == "__main__":
    unittest.main()
