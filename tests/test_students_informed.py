# Tests for the fix "Students were informed" + mode texts + the teacher follows the admin switch (Step 1).
#  - the switch exists for the head of department AND the teacher (a test that fails if it is removed again)
#  - each user has their own value; the Start lesson window reads the CURRENT value every time
#  - the lesson capture box can be used only when "Students were informed" is on
#  - the mode text is right in all 4 states; the sidebar badge is short (one line)
#  - the teacher follows the admin switch at the next page load (no logout, no restart)
# Run from the project folder:  python -m unittest tests.test_students_informed -v

import unittest
from unittest import mock

import config
from app import app
from tests.test_capture_database import FETCH, HEAD, TEACHER
from tests.test_capture_lesson_control import OTHER, ControlTestCase
from web import capture_store
from database import db


def visible(html):
    return html.split("window.I18N")[0]


class TestSwitchExists(ControlTestCase):
    def test_settings_has_the_switch_for_admin_and_teacher(self):
        """Fails if the "Students were informed" switch is removed from Settings & Help again."""
        for account in (HEAD, TEACHER):
            page = visible(self.client(account).get("/settings").data.decode())
            self.assertIn('id="students-informed"', page, account["role"])
            self.assertIn("Students were informed", page, account["role"])
            self.assertNotIn("student notice shown or handed out", page, account["role"])   # short label only

    @mock.patch.object(config, "CAPTURE_CRITICAL", True)
    def test_start_window_has_no_students_informed_switch(self):
        """Consent update: capture consent is the head of department's decision, so the Start window has only
        the capture box - no "Students were informed" switch and no hint about it."""
        page = visible(self.client().get("/live").data.decode())
        self.assertIn('id="class-capture"', page)
        self.assertNotIn('id="dialog-informed"', page)
        self.assertNotIn("Students were informed", page.split('id="class-dialog"')[1].split("</dialog>")[0])


class TestOwnValue(ControlTestCase):
    def test_each_user_has_their_own_value(self):
        teacher, head = self.client(), self.client(HEAD)
        teacher.post("/api/students-informed", headers=FETCH, json={"on": False})
        head.post("/api/students-informed", headers=FETCH, json={"on": True})
        self.assertFalse(teacher.get("/api/students-informed").get_json()["informed"])
        self.assertTrue(head.get("/api/students-informed").get_json()["informed"])

    def test_window_reads_the_current_value_also_after_settings_change(self):
        teacher = self.client()
        teacher.post("/api/students-informed", headers=FETCH, json={"on": False})
        self.assertFalse(teacher.get("/api/students-informed").get_json()["informed"])
        settings = {"threshold": 25, "trigger_seconds": 60, "sound": False, "discreet": True, "camera_source": "0",
                    "students_informed": True, "name": "Demo Teacher", "email": TEACHER["email"]}
        teacher.post("/api/settings", headers=FETCH, json=settings)           # changed on Settings & Help
        self.assertTrue(teacher.get("/api/students-informed").get_json()["informed"])
        self.assertIn('id="students-informed" checked', teacher.get("/settings").data.decode())

    @mock.patch.object(config, "CAPTURE_CRITICAL", True)
    def test_capture_does_not_depend_on_students_informed(self):
        """Consent update: an allowed class captures whatever "Students were informed" says (that switch is
        only for normal monitoring - a real lesson still needs it when REQUIRE_STUDENTS_INFORMED is on)."""
        teacher = self.client()
        teacher.post("/api/students-informed", headers=FETCH, json={"on": False})
        with mock.patch.object(config, "REQUIRE_STUDENTS_INFORMED", False):
            self.start(teacher, capture=True)
        self.assertTrue(self.engine.capture_watcher.active)


class TestModeTexts(ControlTestCase):
    def badge(self, client):
        page = visible(client.get("/alerts").data.decode())
        return page.split('<span class="mode-text">')[1].split("</span>")[0]

    def test_all_four_states(self):
        teacher = self.client()
        with mock.patch.object(config, "CAPTURE_CRITICAL", False):
            self.assertEqual(self.badge(teacher), "No images")
            self.assertIn("Current mode: Standard — no images", visible(teacher.get("/settings").data.decode()))
        with mock.patch.object(config, "CAPTURE_CRITICAL", True):
            self.assertEqual(self.badge(teacher), "Review available")                   # no lesson running
            self.assertIn("Current mode: Lecturer review: available", visible(teacher.get("/settings").data.decode()))
            self.start(teacher, capture=False)                                          # lesson without it
            self.assertEqual(self.badge(teacher), "No images")
            self.assertIn("Current mode: Standard — no images (this lesson)", visible(teacher.get("/settings").data.decode()))
            self.engine.stop_session()
            self.start(teacher, capture=True)                                           # lesson using it
            self.assertEqual(self.badge(teacher), "Review on")
            self.assertIn("Current mode: Lecturer review: on", visible(teacher.get("/settings").data.decode()))
            teacher.post("/api/capture/pause", headers=FETCH, json={"paused": True})    # paused
            self.assertEqual(self.badge(teacher), "No images")

    def test_badge_opens_privacy_and_data(self):
        self.assertIn('href="/settings#privacy"', visible(self.client().get("/live").data.decode()).split("data-mode-badge")[0][-200:])


class TestTeacherFollowsTheAdminSwitch(ControlTestCase):
    PARTS = ('href="/review"', 'id="capture-chip"', 'id="capture-pause"', 'id="class-capture"', "Review available")

    def test_on_and_off_without_logout(self):
        head, teacher = self.client(HEAD), self.client()
        with mock.patch.object(config, "CAPTURE_CRITICAL", False):                  # restored after the test
            head.post("/api/capture/switch", headers=FETCH, json={"on": True})      # saved in the database
            live = visible(teacher.get("/live").data.decode())                      # the same teacher session
            for part in self.PARTS:
                self.assertIn(part, live, part)
            self.assertNotIn('href="/accepted"', live)                              # never for teachers
            self.assertNotIn('id="capture-switch"', teacher.get("/settings").data.decode())
            self.assertIn("Current mode: Lecturer review: available", visible(teacher.get("/settings").data.decode()))
            head.post("/api/capture/switch", headers=FETCH, json={"on": False})
            live = visible(teacher.get("/live").data.decode())
            for part in self.PARTS:
                self.assertNotIn(part, live, part)

    @mock.patch.object(config, "CAPTURE_CRITICAL", True)
    def test_teacher_sees_only_own_captures(self):
        other_id = db.get_user_by_email(OTHER["email"])["id"]
        other_class = db.create_class(other_id, "IT300", "Other class")
        other_lesson = db.start_session(0, "IT300", False, other_id, other_class, True)
        mine = self.capture()
        theirs = capture_store.add_capture(other_lesson, other_class, other_id, "S09", "fear", 0.9, 3, b"x" * 60, 7)
        teacher = self.client()
        teacher.post("/review", data={"password": TEACHER["password"]})
        page = teacher.get("/review").data.decode()
        self.assertIn(f'data-id="{mine}"', page)
        self.assertNotIn(f'data-id="{theirs}"', page)
        self.assertEqual(teacher.get(f"/captures/{theirs}/photo").status_code, 403)
        self.assertNotIn("Capture settings", visible(page))                         # admin-only link

    @mock.patch.object(config, "CAPTURE_CRITICAL", True)
    def test_admin_review_page_links_to_the_settings(self):
        head = self.client(HEAD)
        head.post("/review", data={"password": HEAD["password"]})
        self.assertIn('href="/settings#privacy"', head.get("/review").data.decode())

    def test_chip_and_pause_stay_visible_while_presenting(self):
        with open("static/css/common.css", encoding="utf-8") as f:
            css = f.read()
        self.assertNotIn("body.presenting #capture-chip", css)
        self.assertNotIn("body.presenting #capture-pause", css)


if __name__ == "__main__":
    unittest.main()
