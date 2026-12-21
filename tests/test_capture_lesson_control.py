# Tests for the privacy update, Step B: on/off control for the head of department and the lecturer.
#  - the admin switch: only the head of department, every change logged (who, when) in the audit log
#  - an older audit log is rebuilt once and keeps every row (hash chain still valid)
#  - the lecturer's lesson box "Capture critical emotions in this lesson": only while the admin switch is on,
#    only if "Students were informed" is ticked; unticked = no capture; saved with the lesson
#  - Pause / Resume capture on the Live Monitor (lecturer of the lesson or head of department)
#  - the mode badge on every page shows the right mode
# Run from the project folder:  python -m unittest tests.test_capture_lesson_control -v

import sqlite3
import unittest
from unittest import mock

import config
from app import app
from tests.test_capture_database import FETCH, HEAD, TEACHER, DatabaseTestCase
from tests.test_capture_flow import FakeCameraEngine
from web import capture_store
from database import db
from web.history import SessionSaver
from web.security import login_limiter

OTHER = {"email": "other@uni.edu", "password": "other-pass-1", "role": "Teacher"}
VIEWER = {"email": "supervisor@uni.edu", "password": "viewer-pass-1", "role": "Viewer"}


class ControlTestCase(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        app.config["TESTING"] = True
        login_limiter.failures.clear()
        self.engine = FakeCameraEngine()                     # a real (not demo) engine without a camera
        self.engine.listener = SessionSaver()
        app.config["ENGINE"] = self.engine
        self.addCleanup(self.engine.stop_session)
        db.create_user("Other Teacher", OTHER["email"], OTHER["password"], "Teacher")
        db.create_user("Supervisor", VIEWER["email"], VIEWER["password"], "Viewer")
        db.save_settings({**db.get_settings(), "students_informed": True})

    def client(self, account=TEACHER):
        client = app.test_client()
        client.post("/login", data=account)
        return client

    def start(self, client, capture):
        return client.post("/api/session/start", headers=FETCH, json={"class_id": 1, "capture": capture})


class TestAdminSwitch(ControlTestCase):
    def test_every_change_is_logged(self):
        with mock.patch.object(config, "CAPTURE_CRITICAL", False):
            head = self.client(HEAD)
            head.post("/api/capture/switch", headers=FETCH, json={"on": True})
            head.post("/api/capture/switch", headers=FETCH, json={"on": False})
        rows = capture_store.audit_log()
        head_id = db.get_user_by_email(HEAD["email"])["id"]
        self.assertEqual([(r["action"], r["user_id"], r["capture_id"]) for r in rows],
                         [("switch_on", head_id, None), ("switch_off", head_id, None)])
        self.assertTrue(capture_store.verify_audit_log()["ok"])

    def test_teacher_cannot_see_or_use_the_switch(self):
        with mock.patch.object(config, "CAPTURE_CRITICAL", True):
            teacher = self.client()
            self.assertNotIn('id="capture-switch"', teacher.get("/settings").data.decode())
            self.assertEqual(teacher.post("/api/capture/switch", headers=FETCH, json={"on": False}).status_code, 403)
            self.assertTrue(config.CAPTURE_CRITICAL)
        self.assertEqual(capture_store.audit_log(), [])

    def test_old_audit_log_is_rebuilt_and_keeps_every_row(self):
        capture_id = self.capture()
        capture_store.add_audit(capture_id, self.teacher["id"], "view", "127.0.0.1")
        with db.connect() as connection:                     # make the table look like before the update
            connection.execute("DROP TRIGGER audit_no_update")
            connection.execute("DROP TRIGGER audit_no_delete")
            old_sql = connection.execute("SELECT sql FROM sqlite_master WHERE name = 'capture_audit_log'").fetchone()[0]
            connection.execute("ALTER TABLE capture_audit_log RENAME TO keep")
            connection.execute(old_sql.replace(", 'switch_on', 'switch_off'", ""))
            connection.execute("INSERT INTO capture_audit_log SELECT * FROM keep")
            connection.execute("DROP TABLE keep")
        before = [tuple(r) for r in capture_store.audit_log()]
        db.init_db()                                          # the start of the dashboard
        self.assertEqual([tuple(r) for r in capture_store.audit_log()], before)
        self.assertTrue(capture_store.verify_audit_log()["ok"])
        capture_store.add_audit(None, self.teacher["id"], "switch_on")          # now allowed
        with self.assertRaises(sqlite3.IntegrityError):                          # and still locked
            self.raw("DELETE FROM capture_audit_log")


class TestLessonBox(ControlTestCase):
    def test_lecturer_cannot_turn_it_on_while_the_admin_switch_is_off(self):
        with mock.patch.object(config, "CAPTURE_CRITICAL", False):
            teacher = self.client()
            self.assertNotIn('id="class-capture"', teacher.get("/live").data.decode())
            self.start(teacher, capture=True)
            self.assertFalse(self.engine.capture_watcher.active)
            self.assertNotIn(self.engine.listener.session_id, capture_store.lessons_using_capture())

    @mock.patch.object(config, "CAPTURE_CRITICAL", True)
    def test_unticked_box_means_no_capture(self):
        teacher = self.client()
        page = teacher.get("/live").data.decode()
        self.assertIn('id="class-capture"', page)
        self.assertNotIn('id="class-capture" checked', page)                    # unticked by default
        self.start(teacher, capture=False)
        self.assertFalse(self.engine.capture_watcher.active)
        self.assertFalse(capture_store.capture_allowed(self.engine.listener.session_id))

    @mock.patch.object(config, "CAPTURE_CRITICAL", True)
    def test_ticked_box_captures_and_is_saved_with_the_lesson(self):
        self.start(self.client(), capture=True)
        lesson = self.engine.listener.session_id
        self.assertTrue(self.engine.capture_watcher.active)
        self.assertTrue(capture_store.capture_allowed(lesson))
        self.assertIn(lesson, capture_store.lessons_using_capture())

    @mock.patch.object(config, "CAPTURE_CRITICAL", True)
    def test_box_needs_a_class_the_head_of_department_allowed(self):
        db.set_class_capture_allowed(1, False)
        teacher = self.client()
        self.assertFalse(teacher.get("/api/classes").get_json()[0]["capture_allowed"])
        self.start(teacher, capture=True)                                       # sent anyway: refused
        self.assertFalse(self.engine.capture_watcher.active)
        self.assertFalse(capture_store.capture_allowed(self.engine.listener.session_id))


@mock.patch.object(config, "CAPTURE_CRITICAL", True)
class TestPauseAndBadge(ControlTestCase):
    def mode(self, client):
        return client.get("/api/live").get_json()["capture"]["mode"]

    def test_pause_stops_capture_and_the_badge_follows(self):
        teacher = self.client()
        self.assertIn("Review available", teacher.get("/live").data.decode().split("window.I18N")[0])   # no lesson yet
        self.start(teacher, capture=True)
        self.assertEqual(self.mode(teacher), "privacy.mode_critical_on")
        self.assertIn("Lecturer review: on", teacher.get("/settings").data.decode().split("window.I18N")[0])
        answer = teacher.post("/api/capture/pause", headers=FETCH, json={"paused": True}).get_json()
        self.assertTrue(answer["paused"])
        self.assertEqual(self.engine.capture_watcher.update(0, [{"id": "S01", "emotion": "sad", "confidence": 99,
                                                                 "box": (0, 0, 100, 100)}], {"S01"}, None, "lecture"), [])
        self.assertEqual(self.mode(teacher), "privacy.mode_standard_lesson")
        teacher.post("/api/capture/pause", headers=FETCH, json={"paused": False})
        self.assertEqual(self.mode(teacher), "privacy.mode_critical_on")

    def test_only_the_lecturer_of_the_lesson_or_the_head_of_department(self):
        self.start(self.client(), capture=True)
        for account, status in ((OTHER, 403), (VIEWER, 403), (HEAD, 200)):
            answer = self.client(account).post("/api/capture/pause", headers=FETCH, json={"paused": True})
            self.assertEqual(answer.status_code, status, account["role"])

    def test_badge_when_the_admin_switch_is_off(self):
        with mock.patch.object(config, "CAPTURE_CRITICAL", False):
            page = self.client().get("/live").data.decode().split("window.I18N")[0]
        self.assertIn("data-mode-badge", page)
        self.assertIn('<span class="mode-text">No images</span>', page)
        self.assertNotIn("(this lesson)", page)

    def test_badge_online_says_photos_only_on_the_classroom_computer(self):
        teacher = self.client()
        with mock.patch.object(config, "ONLINE_MODE", True):
            page = teacher.get("/live", headers={"Cf-Ray": "x"}).data.decode().split("window.I18N")[0]
        self.assertIn("data-mode-badge", page)
        self.assertIn("Photos can only be reviewed on the classroom computer.", page)


if __name__ == "__main__":
    unittest.main()
