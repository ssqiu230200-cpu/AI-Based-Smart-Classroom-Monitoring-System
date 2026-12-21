# Tests for the consent update: consent is the head of department's decision (main switch = the department
# has written consent + "Capture allowed" per class). The teacher only decides to use it in a lesson.
#  - the capture box is active only when the main switch is ON and the class is allowed (no "Students were informed")
#  - a not-allowed class: box disabled with the hint, never captures - also when switched off mid-lesson
#  - main switch OFF: no box at all
#  - teachers cannot see or change the main or the class switches; every change is logged (who, when, which class)
#  - lesson_consent keeps the class, whether it was allowed and whether the teacher used it
#  - mode text "Standard — no images (this class)"; reports + Evaluation show which classes allowed capture
# Run from the project folder:  python -m unittest tests.test_capture_consent -v

import time
import unittest
from unittest import mock

import config
from app import app
from core.capture import crop_face
from tests.test_capture_database import FETCH, HEAD, TEACHER
from tests.test_capture_flow import BOX, FRAME
from tests.test_capture_lesson_control import ControlTestCase
from web import capture_service, capture_store
from database import db


def visible(html):
    return html.split("window.I18N")[0]


class ConsentTestCase(ControlTestCase):
    def setUp(self):
        super().setUp()
        self.other_class = db.create_class(self.teacher["id"], "IT200", "Networks")      # a second class


@mock.patch.object(config, "CAPTURE_CRITICAL", True)
class TestStartWindow(ConsentTestCase):
    def test_box_active_only_for_allowed_classes(self):
        db.set_students_informed(self.teacher["id"], False)          # does not matter for capture any more
        db.set_class_capture_allowed(self.other_class, False)
        teacher = self.client()
        classes = {c["id"]: c["capture_allowed"] for c in teacher.get("/api/classes").get_json()}
        self.assertEqual(classes, {1: True, self.other_class: False})
        page = visible(teacher.get("/live").data.decode())
        self.assertIn('id="class-capture"', page)
        self.assertIn("Capture is switched off for this class.", page)                  # the hint (shown by live_monitor.js)
        self.assertNotIn("Students were informed", page.split('id="class-dialog"')[1].split("</dialog>")[0])

    def test_not_allowed_class_never_captures(self):
        db.set_class_capture_allowed(self.other_class, False)
        teacher = self.client()
        with mock.patch.object(config, "REQUIRE_STUDENTS_INFORMED", False):
            teacher.post("/api/session/start", headers=FETCH, json={"class_id": self.other_class, "capture": True})
        self.assertFalse(self.engine.capture_watcher.active)
        lesson = self.engine.listener.session_id
        self.assertFalse(capture_store.capture_allowed(lesson))
        with db.connect() as connection:
            row = connection.execute("SELECT class_id, class_allowed, capture_chosen FROM lesson_consent "
                                     "WHERE lesson_id = ?", (lesson,)).fetchone()
        self.assertEqual(tuple(row), (self.other_class, 0, 0))
        self.assertIn("Standard — no images (this class)", visible(teacher.get("/settings").data.decode()))

    def test_switched_off_in_the_middle_of_a_lesson(self):
        teacher, head = self.client(), self.client(HEAD)
        self.start(teacher, capture=True)                                               # class 1, allowed
        lesson = self.engine.listener.session_id
        self.assertTrue(self.engine.capture_watcher.active)
        with db.connect() as connection:
            row = connection.execute("SELECT class_id, class_allowed, capture_chosen FROM lesson_consent "
                                     "WHERE lesson_id = ?", (lesson,)).fetchone()
        self.assertEqual(tuple(row), (1, 1, 1))                                         # saved with the lesson
        head.post("/api/capture/class/1", headers=FETCH, json={"allowed": False})
        self.assertFalse(self.engine.capture_watcher.active)                            # stopped at once
        crop = crop_face(FRAME, BOX, 224, 60)
        saved = capture_service.save_capture(lesson, self.teacher["id"], 1,
                                             {"anon_id": "S01", "emotion": "sad", "confidence": 0.8, "crop": crop})
        self.assertIsNone(saved)                                                        # a late photo is refused
        self.assertEqual(capture_store.list_captures(lesson_id=lesson), [])
        self.assertIn('<span class="mode-text">No images</span>', visible(teacher.get("/live").data.decode()))


class TestMainSwitchOff(ConsentTestCase):
    def test_no_box_at_all(self):
        with mock.patch.object(config, "CAPTURE_CRITICAL", False):
            page = visible(self.client().get("/live").data.decode())
        self.assertNotIn('id="class-capture"', page)


@mock.patch.object(config, "CAPTURE_CRITICAL", True)
class TestOnlyTheHeadOfDepartment(ConsentTestCase):
    def test_teacher_cannot_see_or_change_the_switches(self):
        teacher = self.client()
        settings = visible(teacher.get("/settings").data.decode())
        for hidden in ('id="capture-switch"', 'id="capture-classes"', "data-class-capture"):
            self.assertNotIn(hidden, settings, hidden)
        self.assertEqual(teacher.post("/api/capture/class/1", headers=FETCH, json={"allowed": False}).status_code, 403)
        self.assertEqual(teacher.post("/api/capture/switch", headers=FETCH, json={"on": False}).status_code, 403)
        self.assertTrue(db.class_capture_allowed(1))
        self.assertEqual(teacher.get("/manage").status_code, 403)

    def test_head_sees_the_classes_in_the_card_and_on_manage(self):
        head = self.client(HEAD)
        settings = visible(head.get("/settings").data.decode())
        self.assertIn('id="capture-classes"', settings)
        self.assertIn(f'data-class-capture="{self.other_class}" checked', settings)    # default: allowed
        self.assertIn("Switch on only after the department has written consent from the students.", settings)
        head.post(f"/api/capture/class/{self.other_class}", headers=FETCH, json={"allowed": False})
        manage = visible(head.get("/manage").data.decode())
        self.assertIn(f'data-class-capture="{self.other_class}"', manage)
        self.assertNotIn(f'data-class-capture="{self.other_class}" checked', manage)    # the same setting

    def test_every_change_is_logged(self):
        head = self.client(HEAD)
        head.post(f"/api/capture/class/{self.other_class}", headers=FETCH, json={"allowed": False})
        head.post(f"/api/capture/class/{self.other_class}", headers=FETCH, json={"allowed": True})
        head.post("/api/capture/switch", headers=FETCH, json={"on": False})
        head_id = db.get_user_by_email(HEAD["email"])["id"]
        self.assertEqual([(r["action"], r["user_id"], r["class_id"]) for r in capture_store.audit_log()],
                         [("class_off", head_id, self.other_class), ("class_on", head_id, self.other_class),
                          ("switch_off", head_id, None)])
        self.assertTrue(capture_store.verify_audit_log()["ok"])
        with db.connect() as connection:                     # someone changes WHICH class around the locks
            connection.execute("DROP TRIGGER audit_no_update")
            connection.execute("UPDATE capture_audit_log SET class_id = 1 WHERE id = 1")
        self.assertFalse(capture_store.verify_audit_log()["ok"])
        self.assertEqual(head.post("/api/capture/class/9999", headers=FETCH, json={"allowed": False}).status_code, 404)


@mock.patch.object(config, "CAPTURE_CRITICAL", True)
class TestReports(ConsentTestCase):
    def test_evaluation_and_weekly_report_show_the_classes(self):
        db.set_class_capture_allowed(self.other_class, False)
        db.save_summary(self.lesson, {"teacher_id": self.teacher["id"], "class_id": self.other_class,
                                      "started_at": time.time() - 60, "duration_minutes": 50, "avg_students": 10,
                                      "avg_engagement": 55, "high_pct": 30, "medium_pct": 40, "low_pct": 30,
                                      "emotion_totals": {"sad": 1}, "alerts_count": 0, "longest_low_period": 0})
        head = self.client(HEAD)
        self.assertIn("Capture allowed: DEMO101 · Not allowed: IT200", visible(head.get("/evaluation").data.decode()))
        row = head.get("/api/reports/weekly").get_json()["rows"][0]
        self.assertFalse(row["capture_allowed"])
        self.assertIn("not allowed", head.get("/reports/weekly.csv").data.decode())


if __name__ == "__main__":
    unittest.main()
