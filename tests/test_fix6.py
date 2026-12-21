# Tests for the capture / records / weekly / summary fixes of 2026-11-24:
#  - the capture panel says ON only when the capture loop really runs; errors are shown, not silent
#  - a save that is refused is never silent (reason kept for Live Monitor)
#  - weekly reports: Monday 00:00 Asia/Baghdad, the current week includes today
#  - Records (teacher + head of department) with NO lessons: an empty message, never an error
#  - lesson report: the "better?" answer adds up (one decimal)
# Run from the project folder:  python -m unittest tests.test_fix6 -v

import threading
import time
import unittest
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest import mock

import app as dashboard
from core.capture import CaptureWatcher
from tests.test_capture_moment import plan
from tests.test_teaching_assistant import NOW, ReportDatabase
from web import capture_service, lesson_report, weekly
from database import db


def fake_engine(watcher, alive=True):
    thread = threading.Thread(target=lambda: None)
    if alive:
        thread.is_alive = lambda: True
    return SimpleNamespace(running=True, is_demo=False, capture_watcher=watcher, thread=thread,
                           session_meta={"class_allowed": True, "capture_chosen": True})


class TestCapturePanelTruth(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(dashboard.capture_rules, "is_enabled", return_value=True)
        patch.start()
        self.addCleanup(patch.stop)
        capture_service.WORKER.last_error = None
        self.watcher = CaptureWatcher()
        self.watcher.reset(plan())

    def test_on_when_the_loop_runs(self):
        panel = dashboard.capture_panel(fake_engine(self.watcher))
        self.assertTrue(panel["on"])
        self.assertIsNone(panel["error"])

    def test_error_turns_it_off_and_is_shown(self):
        self.watcher.fail("capture check failed: test")
        panel = dashboard.capture_panel(fake_engine(self.watcher))
        self.assertFalse(panel["on"])
        self.assertEqual(panel["error"], "capture check failed: test")

    def test_stopped_camera_loop_is_not_on(self):
        panel = dashboard.capture_panel(fake_engine(self.watcher, alive=False))
        self.assertFalse(panel["on"])
        self.assertEqual(panel["error"], "the camera loop stopped")

    def test_limit_reached_is_not_on(self):
        self.watcher.count = self.watcher.plan["settings"]["max_per_lesson"]
        panel = dashboard.capture_panel(fake_engine(self.watcher))
        self.assertFalse(panel["on"])
        self.assertTrue(panel["limit_reached"])

    def test_refused_save_is_not_silent(self):
        with mock.patch.object(capture_service.capture_rules, "is_enabled", return_value=False):
            self.assertIsNone(capture_service.save_capture(1, 1, 1, {}))
        self.assertIn("switched off", capture_service.WORKER.last_error)
        panel = dashboard.capture_panel(fake_engine(self.watcher))
        self.assertFalse(panel["on"])
        capture_service.WORKER.last_error = None


class TestWeekInBaghdad(unittest.TestCase):
    def test_monday_start_and_baghdad_midnight(self):
        self.assertEqual(weekly.week_monday(today=date(2026, 11, 24)), date(2026, 11, 23))     # Tuesday -> Monday
        self.assertEqual(weekly.week_monday(today=date(2026, 11, 29)), date(2026, 11, 23))     # Sunday -> same week
        self.assertEqual(weekly.week_monday("2026-W48"), date(2026, 11, 23))
        start = datetime.fromtimestamp(weekly._ts(date(2026, 11, 23)), timezone.utc)
        self.assertEqual(start, datetime(2026, 11, 22, 21, 0, tzinfo=timezone.utc))            # 00:00 Baghdad = 21:00 UTC

    def test_current_week_includes_now(self):
        _, info = weekly.week_info()
        self.assertTrue(info["start"] <= time.time() < info["end"])
        self.assertEqual(info["end"] - info["start"], 7 * 86400)


class TestEmptyAndNumbers(ReportDatabase):
    def client(self, user):
        from core.demo import DemoEngine
        dashboard.app.config["ENGINE"] = DemoEngine(seed=0)
        dashboard.app.config["TESTING"] = True
        client = dashboard.app.test_client()
        with client.session_transaction() as s:
            s["user_id"] = user["id"]
            s["last_seen"] = time.time()
        return client

    def test_records_empty_state_teacher_and_admin(self):
        admin = db.get_user_by_email(db.DEFAULT_ACCOUNTS[1]["email"])
        for user in (self.teacher, admin):
            for url in ("/records", "/records/my-week"):
                page = self.client(user).get(url)
                self.assertEqual(page.status_code, 200, url)
        page = self.client(self.teacher).get("/records").data.decode().split("window.I18N")[0]
        self.assertIn("No finished lessons match these filters.", page)
        page = self.client(admin).get("/records/department-week").data.decode().split("window.I18N")[0]
        self.assertIn("No lessons this week.", page)

    def test_weekly_counts_the_same_lessons_as_records(self):
        monday = weekly.week_monday()
        start = weekly._ts(monday) + 9 * 3600
        self.lesson(self.teacher["id"], self.class_a, start, engagement=40)
        empty = db.start_session(start + 7200, "class", False, self.teacher["id"], self.class_a)   # no face counted
        db.end_session(empty, start + 7800)
        db.save_summary(empty, {"teacher_id": self.teacher["id"], "class_id": self.class_a, "started_at": start + 7200,
                                "duration_minutes": 10, "avg_students": 0, "avg_engagement": 0, "high_pct": 0,
                                "medium_pct": 0, "low_pct": 0, "emotion_totals": {}, "alerts_count": 0,
                                "longest_low_period": 0})
        records = lesson_report.lesson_rows(self.teacher["id"], start=monday, end=monday)
        report = weekly.my_weekly(self.teacher["id"])
        self.assertEqual(report["lessons"], len(records))                 # both lessons, like Records
        self.assertEqual(report["engagement"], 40.0)                     # the empty lesson is not averaged in

    def test_better_answer_adds_up(self):
        self.lesson(self.teacher["id"], self.class_a, NOW - 86400, engagement=60.4)
        sid = self.lesson(self.teacher["id"], self.class_a, NOW, engagement=49.5)
        answer = lesson_report.build_report(sid)["answers"]["better"]
        self.assertIn("10.9 points lower", answer)
        self.assertIn("(49.5% vs 60.4%)", answer)


if __name__ == "__main__":
    unittest.main()
