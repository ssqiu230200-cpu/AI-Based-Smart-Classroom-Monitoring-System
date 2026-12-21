# Tests for Step 2 of "Critical emotion capture": the 4 database tables (web/capture_store.py).
#  - an old database gets the new tables and keeps all its data
#  - the database itself refuses wrong values (CHECKs): normal emotions, unknown status, names as IDs, big images
#  - deleting a photo only empties image_enc: the row with the numbers stays, the photo cannot come back
#  - the "Students were informed" tick is kept per lesson (only while the feature is on)
#  - the head of department can change the emotion priority; happy / surprise / neutral stay normal
# Run from the project folder:  python -m unittest tests.test_capture_database -v

import os
import sqlite3
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import config
from app import app
from core import capture_rules
from core.demo import DemoEngine
from web import capture_store
from database import db
from web.history import SessionSaver
from web.security import login_limiter

FETCH = {"X-Requested-With": "fetch"}
HEAD = {"email": "admin@smartclassroom.local", "password": "apass4821", "role": "Administrator"}
TEACHER = {"email": "teacher@smartclassroom.local", "password": "tpass4821", "role": "Teacher"}
SETTINGS = dict(capture_rules.DEFAULT_CAPTURE_SETTINGS)
PHOTO = b"\xff\xd8 pretend-jpeg-face-crop " * 10       # stands for a small JPEG face crop
CAPTURE_TABLES = ("emotion_priority", "lesson_consent", "critical_captures", "capture_audit_log")


class DatabaseTestCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        # Registered FIRST, so it runs LAST: every other clean-up (e.g. engine.stop_session of a subclass,
        # which saves the lesson) finishes while the test database is still selected (Phase 1 fix).
        self.addCleanup(self.restore_database)
        # A test key + a test .env: the real .env and its keys are never read or changed by the tests
        from cryptography.fernet import Fernet
        for patch in (mock.patch.dict(os.environ, {"CAPTURE_KEY": Fernet.generate_key().decode()}),
                      mock.patch.object(config, "ENV_PATH", os.path.join(self.folder.name, ".env"))):
            patch.start()
            self.addCleanup(patch.stop)
        db.init_db()
        self.teacher = db.get_user_by_email(TEACHER["email"])
        self.lesson = db.start_session(time.time(), "DEMO101 · Demo Class", False, self.teacher["id"], 1, True)

    def restore_database(self):
        config.DATABASE_PATH = self.saved
        self.folder.cleanup()

    def capture(self, emotion="sad", confidence=0.8, anon_id="S03", **extra):
        return capture_store.add_capture(self.lesson, 1, self.teacher["id"], anon_id, emotion, confidence,
                                         capture_rules.severity_for(confidence), PHOTO, 7, **extra)

    def raw(self, sql, values=()):
        """Runs SQL directly (as if someone tried to go around capture_store.py)."""
        with db.connect() as connection:
            return connection.execute(sql, values).fetchall()


class TestMigration(DatabaseTestCase):
    def test_old_database_gets_the_tables_and_keeps_its_data(self):
        with db.connect() as connection:                     # make it look like the database before Step 2
            for table in CAPTURE_TABLES:
                connection.execute(f"DROP TABLE {table}")
        users_before = len(db.list_users())
        db.init_db()
        tables = {row["name"] for row in self.raw("SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.assertTrue(set(CAPTURE_TABLES) <= tables)
        self.assertEqual(len(db.list_users()), users_before)
        self.assertEqual(len(self.raw("SELECT * FROM sessions WHERE id = ?", (self.lesson,))), 1)

    def test_running_init_again_changes_nothing(self):
        self.capture()
        capture_store.set_priority({**capture_rules.priority(), "disgust": "normal"}, self.teacher["id"])
        db.init_db()
        self.assertEqual(len(capture_store.list_captures()), 1)
        self.assertEqual(capture_store.get_priority()["disgust"], "normal")      # not reset to config

    def test_no_names_and_no_face_data_columns(self):
        columns = {row["name"] for row in self.raw("PRAGMA table_info(critical_captures)")}
        self.assertEqual(columns, {"id", "lesson_id", "class_id", "teacher_id", "anon_id", "emotion", "confidence",
                                   "severity", "captured_at", "image_enc", "status", "reviewed_by", "reviewed_at",
                                   "delete_after", "image_deleted_at",
                                   "feedback_given",                 # Step 4: 0/1 "Feedback given" (a number)
                                   "alert_number",                   # Step 5: the class alert of that moment
                                   "probabilities",                  # Part 2: the 7 probabilities (numbers only)
                                   "position"})                      # Job 1: seat area, e.g. "front-left" (text only)
        self.assertEqual(self.raw("SELECT * FROM critical_captures"), [])            # empty while the feature is off


class TestDatabaseRefusesWrongValues(DatabaseTestCase):
    INSERT = ("INSERT INTO critical_captures (lesson_id, anon_id, emotion, confidence, severity, captured_at, "
              "image_enc, status, delete_after) VALUES (?, ?, ?, ?, ?, 'x', ?, ?, 'y')")

    def test_checks(self):
        good = [self.lesson, "S01", "sad", 0.8, 2, PHOTO, "pending"]
        self.raw(self.INSERT, good)                                                       # the good row works
        for position, bad in ((2, "happy"), (2, "neutral"), (6, "maybe"), (1, "Ali"), (3, 1.5), (4, 9),
                              (5, b"x" * (capture_store.MAX_IMAGE_BYTES + 1))):
            values = list(good)
            values[position] = bad
            with self.assertRaises(sqlite3.IntegrityError, msg=repr(bad)[:30]):
                self.raw(self.INSERT, values)
        with self.assertRaises(sqlite3.IntegrityError):
            self.raw("UPDATE emotion_priority SET level = 'urgent' WHERE emotion = 'sad'")
        with self.assertRaises(sqlite3.IntegrityError):
            self.raw("INSERT INTO capture_audit_log (action, at) VALUES ('download', 'x')")


class TestCaptures(DatabaseTestCase):
    def test_add_and_list_without_the_photo(self):
        weak = self.capture(confidence=0.62, anon_id="S01")
        strong = self.capture(emotion="angry", confidence=0.9, anon_id="S02")
        rows = capture_store.list_captures()
        self.assertEqual([r["id"] for r in rows], [strong, weak])                         # most severe first
        self.assertNotIn("image_enc", rows[0].keys())
        self.assertEqual(rows[0]["status"], "pending")
        self.assertEqual(rows[0]["has_photo"], 1)
        self.assertEqual(capture_store.get_photo(strong), PHOTO)

    def test_normal_emotions_are_refused(self):
        for emotion in ("happy", "surprise", "neutral"):
            with self.assertRaises(ValueError):
                self.capture(emotion=emotion)
        capture_store.set_priority({**capture_rules.priority(), "fear": "normal"}, self.teacher["id"])
        with self.assertRaises(ValueError):
            self.capture(emotion="fear")                       # switched to normal by the head of department

    def test_delete_after_is_at_most_7_days(self):
        moment = datetime(2026, 11, 5, 9, 0, 0, tzinfo=timezone.utc)
        capture_id = capture_store.add_capture(self.lesson, 1, self.teacher["id"], "S04", "sad", 0.7, 2, PHOTO,
                                               retention_days=30, captured_at=moment)
        row = capture_store.get_capture(capture_id)
        self.assertEqual(row["captured_at"], "2026-11-05T09:00:00Z")
        self.assertEqual(row["delete_after"], capture_store.utc_text(moment + timedelta(days=7)))

    def test_deleting_the_photo_keeps_the_numbers(self):
        capture_id = self.capture()
        capture_store.delete_image(capture_id, "rejected")
        row = capture_store.get_capture(capture_id)
        self.assertEqual((row["status"], row["has_photo"], row["emotion"], row["confidence"]), ("rejected", 0, "sad", 0.8))
        self.assertIsNotNone(row["image_deleted_at"])
        self.assertIsNone(capture_store.get_photo(capture_id))

    def test_rows_cannot_be_deleted_and_photos_cannot_come_back(self):
        capture_id = self.capture()
        capture_store.delete_image(capture_id, "deleted_on_request")
        with self.assertRaises(sqlite3.IntegrityError):
            self.raw("UPDATE critical_captures SET image_enc = ? WHERE id = ?", (PHOTO, capture_id))
        with self.assertRaises(sqlite3.IntegrityError):
            self.raw("DELETE FROM critical_captures WHERE id = ?", (capture_id,))
        self.assertEqual(len(capture_store.list_captures()), 1)

    def test_counts_and_filters(self):
        first = self.capture(anon_id="S01")
        self.capture(emotion="fear", anon_id="S02")
        capture_store.delete_image(first, "rejected")
        counts = capture_store.count_by_status(lesson_id=self.lesson)
        self.assertEqual(counts, {"pending": 1, "accepted": 0, "rejected": 1, "expired": 0, "deleted_on_request": 0})
        self.assertEqual(len(capture_store.list_captures(emotion="fear")), 1)
        self.assertEqual(capture_store.list_captures(teacher_id=999), [])

    def test_severity(self):
        self.assertEqual([capture_rules.severity_for(c) for c in (0.6, 0.75, 0.9)], [1, 2, 3])

    def test_audit_log(self):
        capture_id = self.capture()
        capture_store.add_audit(capture_id, self.teacher["id"], "view", "127.0.0.1")
        self.assertEqual([r["action"] for r in capture_store.audit_log(capture_id)], ["view"])
        with self.assertRaises(ValueError):
            capture_store.add_audit(capture_id, self.teacher["id"], "download")


class TestConsent(DatabaseTestCase):
    def start(self, informed, enabled):
        saver = SessionSaver()
        with mock.patch.object(capture_rules, "is_enabled", lambda: enabled):
            saver("session_started", {"started_at": time.time(), "class_name": "x", "demo": False,
                                      "teacher_id": self.teacher["id"], "class_id": 1, "students_informed": informed})
        return saver.session_id

    def test_tick_is_kept_per_lesson(self):
        informed = self.start(True, enabled=True)
        not_informed = self.start(False, enabled=True)
        self.assertTrue(capture_store.students_informed(informed))
        self.assertFalse(capture_store.students_informed(not_informed))

    def test_nothing_is_written_while_the_feature_is_off(self):
        lesson = self.start(True, enabled=False)
        self.assertFalse(capture_store.students_informed(lesson))
        self.assertEqual(self.raw("SELECT * FROM lesson_consent"), [])


@mock.patch.object(config, "CAPTURE_CRITICAL", True)
class TestPriorityOnTheSettingsPage(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        login_limiter.failures.clear()

    def client(self, account):
        client = app.test_client()
        client.post("/login", data=account)
        return client

    def test_head_of_department_changes_the_priority(self):
        head = self.client(HEAD)
        levels = {**capture_rules.priority(), "disgust": "normal"}
        answer = head.post("/api/capture/settings", headers=FETCH, json={**SETTINGS, "priority": levels})
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(capture_store.get_priority()["disgust"], "normal")
        row = self.raw("SELECT updated_by FROM emotion_priority WHERE emotion = 'disgust'")[0]
        self.assertEqual(row["updated_by"], db.get_user_by_email(HEAD["email"])["id"])
        self.assertIn("Disgust → Normal", head.get("/model").data.decode())

    def test_happy_can_never_be_critical(self):
        levels = {**capture_rules.priority(), "happy": "critical"}
        answer = self.client(HEAD).post("/api/capture/settings", headers=FETCH, json={**SETTINGS, "priority": levels})
        self.assertEqual(answer.status_code, 400)
        self.assertEqual(answer.get_json()["message"], "Happy, surprise and neutral are always normal.")
        self.assertEqual(capture_store.get_priority()["happy"], "normal")

    def test_teacher_cannot_change_it(self):
        levels = {**capture_rules.priority(), "sad": "normal"}
        answer = self.client(TEACHER).post("/api/capture/settings", headers=FETCH, json={**SETTINGS, "priority": levels})
        self.assertEqual(answer.status_code, 403)
        self.assertEqual(capture_store.get_priority()["sad"], "critical")


if __name__ == "__main__":
    unittest.main()
