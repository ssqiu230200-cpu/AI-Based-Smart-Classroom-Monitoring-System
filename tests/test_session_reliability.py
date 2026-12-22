# Phase 1 (Dec 2026): session reliability - regression tests
#  - double Start (same tab, second tab, other teacher, 5 clicks at the same moment) -> one lesson, nothing changed
#  - only the lesson's teacher (v1.3.1: or who started it) can stop / change the running lesson (server-side);
#    the head of department only watches a teacher's lesson
#  - a refresh / second tab finds the same running lesson; double Stop stays safe
#  - a lesson whose database row cannot be saved is not run unsaved
#  - one dashboard per database (instance lock); a second instance or a maintenance tool never closes a running lesson
#  - an interrupted lesson is marked 'interrupted' (never 'completed'), its saved seconds are kept
#  - migration version 2: apply / again / rollback / apply keeps every row; old lessons keep status NULL
# Run from the project folder:  python -m unittest tests.test_session_reliability -v

import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import config
import app as app_module
from app import app
from core.demo import DemoEngine
from tools.database import migrate_database
from database import db, instance_lock, migrations
from web.history import SessionSaver

FETCH = {"X-Requested-With": "fetch"}
TEACHER = {"email": "teacher@smartclassroom.local", "password": "tpass4821"}
ADMIN = {"email": "admin@smartclassroom.local", "password": "apass4821"}
OTHER = {"email": "other.teacher@smartclassroom.local", "password": "Other-teacher-2026"}
RECORD = {"total": 3, "high": 1, "medium": 1, "low": 1, "engagement_pct": 50.0, "low_share_pct": 33.3,
          "emotion_counts": {"happy": 1, "neutral": 1, "sad": 1}}
HOLD_LOCK = ("import sys, time; sys.path.insert(0, sys.argv[1]); from database import instance_lock; "
             "print('held' if instance_lock.acquire(sys.argv[2]) else 'busy', flush=True); time.sleep(float(sys.argv[3]))")
PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class SessionTestCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        self.addCleanup(self.restore, saved)
        db.init_db()
        other_id = db.create_user("Other Teacher", OTHER["email"], OTHER["password"], "Teacher")
        self.other_class = db.create_class(other_id, "IT300", "Other class")
        self.teacher = db.get_user_by_email(TEACHER["email"])
        self.engine = DemoEngine(seed=0)
        self.saver = SessionSaver()
        self.engine.listener = self.saver
        app.config.update(TESTING=True, ENGINE=self.engine, SAVER=self.saver)
        app.config.pop("SETTINGS_WAITING", None)

    def restore(self, saved):
        self.engine.stop_session()
        app.config.pop("SAVER", None)
        app.config.pop("SETTINGS_WAITING", None)
        instance_lock.release(config.DATABASE_PATH)
        config.DATABASE_PATH = saved
        self.folder.cleanup()

    def client(self, who):
        client = app.test_client()
        client.post("/login", data=who)
        return client

    def start(self, client, **data):
        return client.post("/api/session/start", json=data, headers=FETCH)

    def sessions(self):
        with db.connect() as connection:
            return [dict(r) for r in connection.execute("SELECT * FROM sessions ORDER BY id")]


class TestStartStop(SessionTestCase):
    def test_second_tab_start_changes_nothing(self):
        tab1, tab2 = self.client(TEACHER), self.client(TEACHER)
        self.assertEqual(self.start(tab1, activity="lecture").status_code, 200)
        meta, name, plan = dict(self.engine.session_meta), self.engine.class_name, self.engine.capture_plan
        second = self.start(tab2, activity="quiz", capture=True)
        self.assertEqual(second.status_code, 409)
        self.assertTrue(second.get_json()["already_running"])
        self.assertEqual(second.get_json()["lesson_id"], self.saver.session_id)
        self.assertEqual(self.engine.session_meta, meta)                       # class / capture choice unchanged
        self.assertEqual(self.engine.class_name, name)
        self.assertEqual(self.engine.capture_plan, plan)
        self.assertEqual(self.engine.activity, "lecture")                      # not the second tab's "quiz"
        self.assertEqual(len(self.sessions()), 1)
        self.assertEqual(self.sessions()[0]["status"], "running")

    def test_other_teacher_start_cannot_take_over(self):
        self.start(self.client(TEACHER))
        meta = dict(self.engine.session_meta)
        answer = self.start(self.client(OTHER), class_id=self.other_class)
        self.assertEqual(answer.status_code, 409)
        self.assertEqual(self.engine.session_meta, meta)
        self.assertEqual(len(self.sessions()), 1)

    def test_five_starts_at_the_same_moment_make_one_lesson(self):
        clients = [self.client(TEACHER) for _ in range(5)]
        codes, gate = [], threading.Barrier(5)

        def click(client):
            gate.wait()
            codes.append(self.start(client).status_code)
        threads = [threading.Thread(target=click, args=(c,)) for c in clients]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(codes), [200, 409, 409, 409, 409])
        self.assertEqual(len(self.sessions()), 1)

    def test_refresh_and_second_tab_find_the_same_lesson(self):
        tab1 = self.client(TEACHER)
        self.start(tab1)
        lesson = self.saver.session_id
        self.assertEqual(tab1.get("/api/live").get_json()["lesson"], {"id": lesson, "may_control": True})
        self.assertEqual(self.client(TEACHER).get("/api/live").get_json()["lesson"]["id"], lesson)
        other = self.client(OTHER).get("/api/live").get_json()
        self.assertEqual(other["lesson"], {"id": lesson, "may_control": False})
        self.assertTrue(other["running"])

    def test_double_stop_is_safe(self):
        tab = self.client(TEACHER)
        self.start(tab)
        time.sleep(1.2)
        first = tab.post("/api/session/stop", headers=FETCH)
        session = self.sessions()[0]
        second = tab.post("/api/session/stop", headers=FETCH)
        self.assertEqual((first.status_code, second.status_code), (200, 200))
        self.assertEqual(first.get_json()["report_url"], second.get_json()["report_url"])
        self.assertEqual(self.sessions()[0]["ended_at"], session["ended_at"])           # end time not moved
        self.assertEqual(self.sessions()[0]["status"], "completed")
        db.end_session(session["id"], session["ended_at"] + 999)                        # a late call changes nothing
        self.assertEqual(self.sessions()[0]["ended_at"], session["ended_at"])

    def test_failed_database_save_does_not_run_the_lesson(self):
        with mock.patch.object(db, "start_session", side_effect=sqlite3.OperationalError("database is locked")):
            answer = self.start(self.client(TEACHER))
        self.assertEqual(answer.status_code, 503)
        self.assertFalse(self.engine.running)
        self.assertEqual(self.sessions(), [])


class TestOwnership(SessionTestCase):
    def setUp(self):
        super().setUp()
        self.start(self.client(TEACHER), activity="lecture")
        self.other = self.client(OTHER)

    def test_other_teacher_cannot_stop_or_change_the_lesson(self):
        self.assertEqual(self.other.post("/api/session/stop", headers=FETCH).status_code, 403)
        self.assertTrue(self.engine.running)
        self.assertEqual(self.other.post("/api/activity", json={"activity": "quiz"}, headers=FETCH).status_code, 403)
        self.assertEqual(self.engine.activity, "lecture")
        self.assertEqual(self.other.post("/api/labels", json={"show": False}, headers=FETCH).status_code, 403)
        self.assertTrue(self.engine.show_labels)
        self.assertEqual(self.other.post("/api/coach/quiet", headers=FETCH).status_code, 403)
        self.assertEqual(self.other.post("/api/instant/mute", json={"muted": True}, headers=FETCH).status_code, 403)
        self.assertEqual(self.other.post("/api/camera/source", json={"retry": True}, headers=FETCH).status_code, 403)
        self.assertEqual(len(self.sessions()), 1)                               # no restart = no second lesson

    def test_other_teacher_settings_wait_for_the_next_lesson(self):
        before = self.engine.alert_monitor.threshold
        answer = self.other.post("/api/settings", headers=FETCH, json={
            "threshold": 45, "trigger_seconds": 60, "sound": False, "camera_source": "demo",
            "name": "Other Teacher", "email": OTHER["email"]})
        self.assertEqual(answer.status_code, 200)
        self.assertIn("next lesson", answer.get_json()["message"])
        self.assertEqual(self.engine.alert_monitor.threshold, before)          # the running lesson keeps its own
        self.client(TEACHER).post("/api/session/stop", headers=FETCH)
        self.start(self.client(OTHER), class_id=self.other_class)
        self.assertEqual(self.engine.alert_monitor.threshold, 45)               # used from the next Start

    def test_newest_saved_settings_win_at_the_next_start(self):
        base = {"trigger_seconds": 60, "sound": False, "camera_source": "demo"}
        self.other.post("/api/settings", headers=FETCH, json={**base, "threshold": 45, "name": "Other Teacher",
                                                              "email": OTHER["email"]})
        owner = self.client(TEACHER)
        owner.post("/api/settings", headers=FETCH, json={**base, "threshold": 30, "name": "Demo Teacher",
                                                         "email": TEACHER["email"]})      # later, by the lesson's teacher
        self.assertEqual(self.engine.alert_monitor.threshold, 30)
        owner.post("/api/session/stop", headers=FETCH)
        self.start(owner)
        self.assertEqual(self.engine.alert_monitor.threshold, 30)             # not the older 45

    def test_lesson_without_an_owner_works_as_before(self):
        self.client(TEACHER).post("/api/session/stop", headers=FETCH)
        self.engine.session_meta = {"teacher_id": None, "class_id": None}
        self.engine.start_session()                                    # started by the program itself (no teacher)
        self.assertEqual(self.other.post("/api/activity", json={"activity": "quiz"}, headers=FETCH).status_code, 200)
        self.assertTrue(self.client(OTHER).get("/api/live").get_json()["lesson"]["may_control"])

    def test_owner_controls_head_of_department_only_watches(self):
        owner = self.client(TEACHER)
        self.assertEqual(owner.post("/api/activity", json={"activity": "group"}, headers=FETCH).status_code, 200)
        # v1.3.1: the head of department watches a teacher's lesson (Live class) and cannot change or stop it
        admin = self.client(ADMIN)
        self.assertEqual(admin.post("/api/session/stop", headers=FETCH).status_code, 403)
        self.assertEqual(admin.post("/api/activity", json={"activity": "quiz"}, headers=FETCH).status_code, 403)
        self.assertTrue(self.engine.running)
        self.assertEqual(owner.post("/api/session/stop", headers=FETCH).status_code, 200)
        self.assertFalse(self.engine.running)
        self.assertEqual(self.sessions()[0]["status"], "completed")


class TestRecoveryAndInstances(unittest.TestCase):
    """Uses its own database file (not the shared test 'real' database)."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "lessons.db")
        self.addCleanup(self.restore, saved)
        db.init_db()
        self.teacher = db.get_user_by_email(TEACHER["email"])

    def restore(self, saved):
        instance_lock.release(config.DATABASE_PATH)
        config.DATABASE_PATH = saved
        self.folder.cleanup()

    def open_lesson(self, seconds_ago, records=5):
        start = time.time() - seconds_ago
        lesson = db.start_session(start, "C", False, self.teacher["id"], 1, True)
        for i in range(records):
            db.add_record(lesson, dict(RECORD, time=start + i))
        return lesson, start

    def other_dashboard(self, seconds=30):
        """A second program that holds the dashboard lock (like a running dashboard)."""
        process = subprocess.Popen([sys.executable, "-c", HOLD_LOCK, PROJECT, config.DATABASE_PATH, str(seconds)],
                                   stdout=subprocess.PIPE, text=True)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        self.assertEqual(process.stdout.readline().strip(), "held")
        return process

    def wait_until_windows_releases_the_lock(self, seconds=5.0):
        """Windows frees the lock of an ended process a moment AFTER process.wait() returns ("the time it takes
        ... depends upon available system resources", Microsoft LockFileEx documentation). Measured on this
        laptop (100 runs each): idle 2 % still locked right after wait(), max 2.3 ms; under CPU load 100 %,
        median 56 ms, max 452 ms - which made this test fail once during the full suite. Waits at most 5 s;
        a lock that is really held (a running dashboard) never goes away, so the test still fails then."""
        deadline = time.monotonic() + seconds
        while instance_lock.other_holder(config.DATABASE_PATH) and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertFalse(instance_lock.other_holder(config.DATABASE_PATH), "the ended program still holds the lock")

    def test_restart_marks_lesson_interrupted_and_keeps_every_second(self):
        lesson, start = self.open_lesson(3600, records=7)
        db.init_db()                                                   # like the next start of the app
        row = db.get_session(lesson)
        self.assertEqual(row["status"], "interrupted")                 # never 'completed'
        self.assertIsNotNone(row["recovered_at"])
        self.assertEqual(row["ended_at"], start + 6)                   # last saved second, as before
        self.assertEqual(len(db.get_records(lesson)), 7)               # every observation kept
        self.assertIsNotNone(db.get_summary(lesson))                   # summary worked out from the records

    def test_running_dashboard_lesson_is_never_closed_by_another_program(self):
        lesson, _ = self.open_lesson(3600)
        holder = self.other_dashboard()
        self.assertTrue(instance_lock.other_holder(config.DATABASE_PATH))
        db.init_db()                                                   # a second app / a maintenance tool
        self.assertIsNone(db.get_session(lesson)["ended_at"])
        self.assertEqual(db.get_session(lesson)["status"], "running")
        holder.kill()
        holder.wait()
        self.wait_until_windows_releases_the_lock()
        db.init_db()                                                   # the dashboard is gone (e.g. crashed)
        self.assertEqual(db.get_session(lesson)["status"], "interrupted")

    def test_second_dashboard_stops_before_touching_the_database(self):
        lesson, _ = self.open_lesson(3600)
        self.other_dashboard()
        with mock.patch.object(sys, "argv", ["app.py"]), mock.patch.object(db, "init_db") as init, \
                mock.patch.object(app_module, "serve") as serve:
            self.assertEqual(app_module.main(), 3)
        init.assert_not_called()
        serve.assert_not_called()
        self.assertIsNone(db.get_session(lesson)["ended_at"])

    def test_tool_on_real_database_leaves_a_lesson_that_is_saving_now(self):
        with mock.patch.object(config, "PROJECT_DATABASE_PATH", config.DATABASE_PATH):
            busy, _ = self.open_lesson(3, records=3)                   # saved a second just now
            quiet, _ = self.open_lesson(3600)                          # silent for an hour
            db.init_db()
        self.assertIsNone(db.get_session(busy)["ended_at"])
        self.assertEqual(db.get_session(quiet)["status"], "interrupted")

    def test_dashboard_holding_the_lock_recovers_at_once(self):
        lesson, _ = self.open_lesson(5, records=3)
        self.assertTrue(instance_lock.acquire(config.DATABASE_PATH))
        with mock.patch.object(config, "PROJECT_DATABASE_PATH", config.DATABASE_PATH):
            db.init_db()                                               # this IS the only dashboard
        self.assertEqual(db.get_session(lesson)["status"], "interrupted")

    def test_normal_stop_is_completed(self):
        saver = SessionSaver()
        saver("session_started", {"started_at": 100.0, "class_name": "C", "demo": False})
        saver("record", {"record": dict(RECORD, time=101.0), "alert": None})
        saver("session_stopped", {"ended_at": 102.0})
        self.assertEqual(db.get_session(saver.session_id)["status"], "completed")


class TestMigrationVersion2(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "v2.db")
        self.addCleanup(self.restore, saved)
        backups = mock.patch.object(migrate_database, "BACKUPS", os.path.join(self.folder.name, "backups"))
        backups.start()
        self.addCleanup(backups.stop)
        db.init_db()

    def restore(self, saved):
        config.DATABASE_PATH = saved
        self.folder.cleanup()

    def test_apply_again_rollback_apply_keeps_rows_and_old_lessons(self):
        path = config.DATABASE_PATH
        teacher = db.get_user_by_email(TEACHER["email"])
        back = migrate_database.rollback(path, to=1)                    # to version 1 (an "old" database)
        self.assertEqual((back["result"], back["to_version"]), ("OK", 1), back)
        with db.connect() as c:                                         # a lesson of the old version: no status
            c.execute("INSERT INTO sessions (class_name, demo, started_at, ended_at, teacher_id) VALUES ('Old', 0, 1, 2, ?)",
                      (teacher["id"],))
        one = migrate_database.apply(path)
        self.assertEqual(one["result"], "OK", one)
        self.assertEqual(one["tables"]["tables_changed"], [])
        self.assertTrue({"sessions.recovered_at", "sessions.status"} <= set(one["tables"]["columns_added"]))
        self.assertTrue(migrate_database.apply(path)["result"].startswith("already"))
        old = db.get_session(1)
        self.assertIsNone(old["status"])                                # never rewritten
        new = db.start_session(time.time(), "New", False, teacher["id"], 1, True)
        db.add_record(new, dict(RECORD, time=time.time()))
        back = migrate_database.rollback(path, to=1)
        self.assertEqual(back["result"], "OK", back)
        self.assertEqual(back["tables"]["tables_changed"], [])          # every old column of every row kept
        self.assertEqual(len(db.get_records(new)), 1)
        self.assertEqual(migrate_database.apply(path)["result"], "OK")
        with db.connect() as c:
            self.assertEqual(migrations.version(c), migrations.SCHEMA_VERSION)


if __name__ == "__main__":
    unittest.main()
