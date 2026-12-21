# Tests for the final plan Step 3: real-class settings
#  - default alert trigger time 60 s (Settings offers 30 / 60 / 90 / 120 s)
#  - alerts use the whole class over time, so one wrong face cannot cause an alert
#  - demo mode is for testing only: own database, never in the real weekly report or results
# Run from the project folder:  python -m unittest discover tests -v

import os
import tempfile
import time
import unittest
from unittest import mock

import config
import app as app_module
from app import app
from core.demo import DemoEngine
from core.engagement import EMOTIONS, AlertMonitor, class_stats, student_state, update_student
from core.tracker import Track
from database import db
from web.history import SessionSaver

FETCH = {"X-Requested-With": "fetch"}


def prediction(emotion, confidence=0.8):
    """A CNN-like output with most probability on one emotion."""
    rest = (1 - confidence) / (len(EMOTIONS) - 1)
    return [confidence if e == emotion else rest for e in EMOTIONS]


def classroom(emotions):
    """Student states for a class: one smoothed student per emotion in the list."""
    students = []
    for number, emotion in enumerate(emotions, start=1):
        track = Track(number, (0, 0, 10, 10))
        update_student(track, prediction(emotion))
        students.append(student_state(track))
    return students


class TestTriggerTime(unittest.TestCase):
    def test_default_is_60_seconds(self):
        self.assertEqual(config.ALERT_TRIGGER_SECONDS, 60)
        self.assertEqual(AlertMonitor().trigger_seconds, 60)
        self.assertEqual(db.DEFAULT_SETTINGS["trigger_seconds"], 60)

    def test_settings_offer_30_60_90_120(self):
        self.assertEqual([seconds for seconds, _ in app_module.TRIGGER_TIMES], [30, 60, 90, 120])


class TestWholeClassDecisions(unittest.TestCase):
    def test_one_wrong_face_never_causes_an_alert(self):
        # 23 engaged students + 1 face the model gets wrong (always "sad"), for 5 minutes
        stats = class_stats(classroom(["happy"] * 12 + ["neutral"] * 11 + ["sad"]))
        self.assertAlmostEqual(stats["low_share_pct"], 100 / 24)          # 4% - far below 25%
        monitor = AlertMonitor(threshold=25, trigger_seconds=60)
        for second in range(300):
            self.assertIsNone(monitor.update(float(second), stats))
        self.assertEqual(monitor.alerts, [])

    def test_one_odd_prediction_is_smoothed_away(self):
        # A student is happy in 9 of 10 predictions; one wrong "angry" frame does not change the label
        track = Track(1, (0, 0, 10, 10))
        for _ in range(9):
            update_student(track, prediction("happy"))
        state = update_student(track, prediction("angry", confidence=0.95))
        self.assertEqual(state["emotion"], "happy")
        self.assertTrue(state["participating"])

    def test_short_dip_below_trigger_time_gives_no_alert(self):
        low = class_stats(classroom(["sad"] * 8 + ["happy"] * 16))        # 33% low
        fine = class_stats(classroom(["sad"] * 2 + ["happy"] * 22))       # 8% low
        monitor = AlertMonitor(threshold=25, trigger_seconds=60)
        for second in range(59):                                          # 59 s above the threshold
            self.assertIsNone(monitor.update(float(second), low))
        self.assertIsNone(monitor.update(59.0, fine))                     # back below: timer starts again
        self.assertEqual(monitor.alerts, [])

    def test_alert_after_60_seconds_of_whole_class_low_share(self):
        low = class_stats(classroom(["sad"] * 8 + ["happy"] * 16))
        monitor = AlertMonitor(threshold=25, trigger_seconds=60)
        events = [monitor.update(float(second), low) for second in range(61)]
        self.assertEqual(events.count("started"), 1)
        self.assertEqual(events.index("started"), 60)


class DemoDatabaseTestCase(unittest.TestCase):
    """A temporary real database and a temporary demo database."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved_paths = (config.DATABASE_PATH, config.REAL_DATABASE_PATH, config.DEMO_DATABASE_PATH)
        config.DATABASE_PATH = config.REAL_DATABASE_PATH = os.path.join(self.folder.name, "real.db")
        config.DEMO_DATABASE_PATH = os.path.join(self.folder.name, "demo.db")
        db.init_db()

    def tearDown(self):
        config.DATABASE_PATH, config.REAL_DATABASE_PATH, config.DEMO_DATABASE_PATH = self.saved_paths
        self.folder.cleanup()

    def count_sessions(self, path):
        current, config.DATABASE_PATH = config.DATABASE_PATH, path
        try:
            with db.connect() as connection:
                return connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
        finally:
            config.DATABASE_PATH = current


class TestDemoNeverInRealDatabase(DemoDatabaseTestCase):
    def test_demo_lesson_is_saved_only_in_the_demo_database(self):
        db.prepare_demo_database()
        self.assertTrue(db.in_demo_database())
        # Accounts are copied, so the same teacher logins work in demo mode
        self.assertIsNotNone(db.get_user_by_email(db.DEFAULT_ACCOUNTS[0]["email"]))

        saver = SessionSaver()
        saver("session_started", {"started_at": 1000.0, "class_name": "Demo", "demo": True})
        saver("session_stopped", {"ended_at": 1060.0})
        self.assertEqual(self.count_sessions(config.DEMO_DATABASE_PATH), 1)
        self.assertEqual(self.count_sessions(config.REAL_DATABASE_PATH), 0)

    def test_real_database_hides_old_demo_lessons(self):
        # e.g. demo lessons saved by an older version: never in the Alerts list or weekly report
        real_id = db.start_session(time.time() - 600, "Real", demo=False)
        db.start_session(time.time() - 500, "Demo", demo=True)
        self.assertEqual([s["id"] for s in db.list_sessions()], [real_id])
        for session_id in (real_id, real_id + 1):
            with db.connect() as connection:
                connection.execute(
                    "INSERT INTO session_summary (session_id, teacher_id, class_id, started_at, duration_minutes, "
                    "avg_students, avg_engagement, high_pct, medium_pct, low_pct, emotion_totals, alerts_count, "
                    "longest_low_period) VALUES (?, NULL, NULL, ?, 10, 20, 60, 40, 40, 20, '{}', 0, 0)",
                    (session_id, time.time() - 600))
        summaries = db.summaries_between(time.time() - 3600, time.time())
        self.assertEqual([s["session_id"] for s in summaries], [real_id])

    def test_demo_switched_on_in_real_mode_is_not_saved(self):
        app.config["TESTING"] = True
        app.config["SAVER"] = SessionSaver()
        old_engine = DemoEngine(seed=0)
        app.config["ENGINE"] = old_engine
        try:
            app_module.switch_source("demo")
            engine = app.config["ENGINE"]
            self.assertTrue(engine.is_demo)
            self.assertIsNone(engine.listener)                 # nothing goes to the real database
        finally:
            app.config["ENGINE"].stop_session()
            app.config.pop("SAVER", None)


class TestDemoPages(DemoDatabaseTestCase):
    def setUp(self):
        super().setUp()
        db.prepare_demo_database()
        app.config["ENGINE"] = DemoEngine(seed=0)              # not started - only needed for the pages
        app.config["TESTING"] = True
        self.client = app.test_client()

    def login(self):
        self.client.post("/login", data={"email": "teacher@smartclassroom.local",
                                         "password": "tpass4821", "role": "Teacher"})

    def test_demo_label_on_every_page(self):
        self.assertIn("DEMO — simulated data".encode(), self.client.get("/login").data)
        self.login()
        for page in ("/live", "/alerts", "/settings"):
            self.assertIn("DEMO — simulated data".encode(), self.client.get(page).data, page)

    def test_camera_cannot_be_chosen_in_the_demo_database(self):
        db.save_settings({"camera_source": "demo"})
        self.login()
        response = self.client.post("/api/camera/source", json={"source": 0}, headers=FETCH)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(db.get_settings()["camera_source"], "demo")       # not changed


class TestDemoSwitchedOff(DemoDatabaseTestCase):
    """config.DEMO_MODE = False: real data only - no demo choices on the pages, --demo refused."""

    def setUp(self):
        super().setUp()
        self.patch = mock.patch.object(config, "DEMO_MODE", False)
        self.patch.start()
        app.config["ENGINE"] = DemoEngine(seed=0)      # engine object only needed to draw the pages
        app.config["TESTING"] = True
        self.client = app.test_client()
        self.client.post("/login", data={"email": "teacher@smartclassroom.local",
                                         "password": "tpass4821", "role": "Teacher"})

    def tearDown(self):
        self.patch.stop()
        super().tearDown()

    def test_no_demo_choices_on_the_pages(self):
        self.assertNotIn("Demo mode · simulated classroom", self.client.get("/settings").data.decode())
        self.assertNotIn('id="camera-demo"', self.client.get("/live").data.decode())

    def test_start_demo_is_refused(self):
        with mock.patch("sys.argv", ["app.py", "--demo"]), mock.patch.object(app_module, "serve") as run:
            app_module.main()
        run.assert_not_called()                          # the server does not start in demo mode
        self.assertFalse(db.in_demo_database())


if __name__ == "__main__":
    unittest.main()
