# Tests for the final plan Step 7: real-classroom rules
#  activity choice, small classes, automatic 3-minute check, tips that worked, discreet, presenting
# Run from the project folder:  python -m unittest discover tests -v

import os
import tempfile
import time
import unittest
from types import SimpleNamespace

import config
from app import app
from core.advisor import best_suggestion
from core.coach import Coach
from core.demo import DemoEngine
from core.engagement import AlertMonitor
from database import db
from web.history import SessionSaver
from web.reports import weekly_report

START = 1_800_000_000.0
FETCH = {"X-Requested-With": "fetch"}


def timeline(until, engagement, low_share=10, faces=20, step=5):
    records = []
    for t in range(0, int(until - START) + 1, step):
        e = engagement(t) if callable(engagement) else engagement
        low = round(faces * low_share / 100)
        records.append({"time": START + t, "total": faces, "high": (faces - low) // 2,
                        "medium": faces - low - (faces - low) // 2, "low": low, "engagement_pct": e,
                        "low_share_pct": low_share, "emotion_counts": {"happy": 8, "neutral": 8, "sad": 4}})
    return records


def alert(number, started, ended=None):
    return SimpleNamespace(number=number, started_at=started, fired_at=started + 60, ended_at=ended)


def at(minutes):
    return START + 60 * minutes


def stats(total, low):
    return {"total": total, "low_share_pct": 100 * low / total, "not_participating": low,
            "low_emotion_counts": {"sad": low}}


class TestSmallClasses(unittest.TestCase):
    def test_small_class_waits_twice_as_long(self):
        monitor = AlertMonitor(threshold=25, trigger_seconds=60)
        events = [monitor.update(float(t), stats(4, 2)) for t in range(121)]      # 2 of 4 = 50%
        self.assertEqual(events.index("started"), 120)

    def test_normal_class_waits_the_normal_time(self):
        monitor = AlertMonitor(threshold=25, trigger_seconds=60)
        events = [monitor.update(float(t), stats(24, 8)) for t in range(61)]
        self.assertEqual(events.index("started"), 60)

    def test_coach_shows_counts_for_a_small_class(self):
        coach = Coach()
        coach.reset(START)
        now = at(12)
        message = coach.update(now, timeline(now, 30, low_share=50, faces=4), [alert(1, now - 60)])
        self.assertTrue(message["headline"].startswith("2 of 4 students engaged"))
        self.assertNotIn("%", message["headline"])


class TestActivity(unittest.TestCase):
    def setUp(self):
        self.coach = Coach()
        self.coach.reset(START)

    def test_quiz_and_video_have_no_messages(self):
        for activity in ("quiz", "video"):
            self.coach.reset(START)
            self.coach.activity = activity
            now = at(12)
            self.assertIsNone(self.coach.update(now, timeline(now, 30, 50), [alert(1, now - 60)]))
            self.assertIsNone(self.coach.update(at(20), timeline(at(20), 30, 50), []))

    def test_group_work_has_fewer_class_checks(self):
        self.coach.activity = "group"
        self.assertIsNone(self.coach.update(at(10), timeline(at(10), 52), []))     # lecture would check now
        self.assertEqual(self.coach.update(at(20), timeline(at(20), 52), [])["kind"], "check")

    def test_quiz_pauses_alerts(self):
        monitor = AlertMonitor(threshold=25, trigger_seconds=60)
        for t in range(61):
            monitor.update(float(t), stats(24, 8))
        self.assertIsNotNone(monitor.active_alert)
        self.assertEqual(monitor.pause(61.0), "resolved")
        self.assertIsNone(monitor.active_alert)

    def test_engine_saves_the_activity_with_each_second(self):
        engine = DemoEngine(seed=1)
        engine.set_activity("group")
        engine.start_session()
        try:
            time.sleep(1.6)
            self.assertEqual(engine.timeline_copy()[-1]["activity"], "group")
            self.assertEqual(engine.snapshot()["activity"], "group")
        finally:
            engine.stop_session()
        with self.assertRaises(ValueError):
            engine.set_activity("party")


class TestThreeMinuteCheck(unittest.TestCase):
    def setUp(self):
        self.coach = Coach()
        self.coach.reset(START)
        self.now = at(12)
        self.first = self.coach.update(self.now, timeline(self.now, 40, 35), [alert(1, self.now - 60)])

    def later(self, engagement_after, seconds=180):
        t = self.now + seconds
        records = timeline(t, lambda s: 40 if s < 12 * 60 else engagement_after, 35)
        return self.coach.update(t, records, [alert(1, self.now - 60)]), self.coach.take_checks()

    def test_not_better_gives_a_different_tip_without_a_click(self):
        message, checks = self.later(41)
        self.assertEqual(message["kind"], "follow_up")
        self.assertNotEqual(message["tip_id"], self.first["tip_id"])
        self.assertTrue(message["headline"].startswith("3 min later: 40% → 41%"))
        self.assertEqual(checks[0]["result"], "not_better")
        self.assertEqual(checks[0]["answer"], "none")            # the teacher did not click
        self.assertEqual(checks[0]["tip_id"], self.first["tip_id"])

    def test_better_gives_good_news(self):
        self.coach.mark_tried(self.first["tip_id"])               # "I'll try it"
        message, checks = self.later(52)
        self.assertEqual(message["kind"], "good")
        self.assertEqual((checks[0]["result"], checks[0]["answer"]), ("better", "tried"))
        self.assertEqual((checks[0]["engagement_before"], checks[0]["engagement_after"]), (40, 52))

    def test_not_before_3_minutes(self):
        message, checks = self.later(52, seconds=120)
        self.assertEqual(checks, [])
        self.assertIsNone(message)

    def test_saved_but_silent_when_quiet(self):
        self.coach.quiet(self.now + 10)
        message, checks = self.later(41)
        self.assertIsNone(message)
        self.assertEqual(len(checks), 1)


class TestWorkingTips(unittest.TestCase):
    NUMBERS = {"minute_of_lesson": 20, "lesson_length_min": 60, "time_of_day": "10:00", "students_detected": 20,
               "engagement_pct": 40, "low_share_pct": 35, "low_for_seconds": 60, "trend_last_5_min": "falling",
               "top_emotions": {"neutral": 50, "sad": 30}, "alerts_this_lesson": 1, "tips_already_tried": []}

    def test_a_tip_that_worked_before_is_chosen_first(self):
        normal = best_suggestion(self.NUMBERS)
        from core.ai_assistant import standard_suggestions
        third = standard_suggestions(self.NUMBERS)[2]["tip_id"]
        chosen = best_suggestion(self.NUMBERS, working=[third])
        self.assertNotEqual(normal["tip_id"], third)
        self.assertEqual(chosen["tip_id"], third)
        self.assertIn("helped in your earlier lessons", chosen["why"])

    def test_working_tips_from_the_database(self):
        folder = tempfile.TemporaryDirectory()
        saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(folder.name, "test.db")
        try:
            db.init_db()
            teacher = db.get_user_by_email(db.DEFAULT_ACCOUNTS[0]["email"])["id"]
            session = db.start_session(START, "C", False, teacher)
            for tip, result in [("pair_work", "better"), ("pair_work", "better"), ("quick_quiz", "not_better"),
                                ("live_demo", "better"), ("live_demo", "not_better"), ("live_demo", "not_better")]:
                db.save_coach_check(session, {"time": START, "message_time": START, "tip_id": tip, "answer": "none",
                                              "engagement_before": 40, "engagement_after": 50, "result": result})
            self.assertEqual(db.working_tips(teacher), ["pair_work"])          # 2/2; live_demo only 1/3
            self.assertEqual(db.working_tips(teacher + 99), [])                 # another teacher: nothing
        finally:
            config.DATABASE_PATH = saved
            folder.cleanup()


class TestPagesAndSaving(unittest.TestCase):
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

    def tearDown(self):
        self.engine.stop_session()
        app.config.pop("SAVER", None)
        config.DATABASE_PATH = self.saved
        self.folder.cleanup()

    def test_live_page_has_activity_and_presenting(self):
        page = self.client.get("/live").data.decode()
        for part in ('id="activity"', "Group work", "Quiz / Exam", "Video", 'id="presenting-btn"',
                     "Monitoring is running", 'id="presenting-panel"'):
            self.assertIn(part, page)

    def test_settings_page_has_discreet_and_before_the_lesson(self):
        page = self.client.get("/settings").data.decode()
        for part in ('id="discreet"', "Before the lesson", "Windows + P", "Extend", 'id="coach-test"'):
            self.assertIn(part, page)

    def test_activity_api_and_start(self):
        self.assertEqual(self.client.post("/api/activity", json={"activity": "party"}, headers=FETCH).status_code, 400)
        self.assertTrue(self.client.post("/api/activity", json={"activity": "video"}, headers=FETCH).get_json()["ok"])
        self.assertEqual(self.engine.activity, "video")
        self.client.post("/api/session/start", json={"activity": "group"}, headers=FETCH)
        self.assertEqual(self.engine.coach.activity, "group")

    def test_discreet_setting_is_saved_and_applied(self):
        body = {"threshold": 25, "trigger_seconds": 60, "sound": False, "camera_source": "demo",
                "discreet": False, "name": "Demo Teacher", "email": "teacher@smartclassroom.local"}
        self.assertTrue(self.client.post("/api/settings", json=body, headers=FETCH).get_json()["ok"])
        self.assertFalse(db.get_settings()["discreet"])
        self.assertFalse(self.client.get("/api/live").get_json()["settings"]["discreet"])

    def test_minutes_keep_the_activity_and_the_report_shows_it(self):
        saver = SessionSaver()
        teacher = db.get_user_by_email(db.DEFAULT_ACCOUNTS[0]["email"])
        class_id = db.list_classes(teacher["id"])[0]["id"]
        start = time.time() - 600
        saver("session_started", {"started_at": start, "class_name": "C", "demo": False,
                                  "teacher_id": teacher["id"], "class_id": class_id})
        for second in range(0, 600, 10):
            activity = "lecture" if second < 300 else "group"
            engagement = 50 if activity == "lecture" else 70
            saver("record", {"record": {"time": start + second, "total": 20, "high": 10, "medium": 4, "low": 6,
                                        "engagement_pct": engagement, "low_share_pct": 30, "activity": activity,
                                        "emotion_counts": {"happy": 10, "neutral": 4, "sad": 6}}, "alert": None})
        saver("coach_check", {"time": start + 400, "message_time": start + 220, "tip_id": "pair_work",
                              "answer": "tried", "engagement_before": 50, "engagement_after": 70, "result": "better"})
        saver("session_stopped", {"ended_at": start + 600})
        self.assertEqual({m["activity"] for m in db.get_minutes(saver.session_id)}, {"lecture", "group"})
        self.assertEqual(db.get_coach_checks(saver.session_id)[0]["answer"], "tried")
        row = weekly_report()["rows"][0]
        by_activity = {a["activity"]: a["engagement"] for a in row["by_activity"]}
        self.assertEqual(by_activity, {"Lecture": 50, "Group work": 70})


if __name__ == "__main__":
    unittest.main()
