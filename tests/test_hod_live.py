# Tests for v1.3.0 presentation day:
#  - Head of Department live view (/hod/live): view only, class numbers only, no camera, administrator only
#  - "Head of Department is viewing" on the teacher's Live Monitor while a HoD has the class open
#  - two browser sessions at the same time (Teacher + HoD): live updates and the viewing notice
#  - the default-password banner can be hidden by a config setting (portable edition)
#  - LAN mode only when the presentation launcher asks for it (SMART_CLASSROOM_LAN)
#  - "Delete demo data": presentation database only, administrator only, with confirmation
# Run from the project folder:  python -m unittest tests.test_hod_live -v

import os
import re
import tempfile
import time
import unittest
from unittest import mock

import config
import app as app_module
from app import app
from core.demo import DemoEngine
from web import hod_live
from database import db
from web.history import SessionSaver

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEACHER = "teacher@smartclassroom.local"
ADMIN = "admin@smartclassroom.local"


def password(email):
    return db.first_run_password(next(a for a in db.DEFAULT_ACCOUNTS if a["email"] == email))


class TwoDevices(unittest.TestCase):
    """A Teacher and a Head of Department signed in at the same time (two separate browser sessions)."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()
        hod_live.reset()
        self.engine = DemoEngine(seed=0)
        self.saved_saver = app.config.get("SAVER")
        self.engine.listener = app.config["SAVER"] = SessionSaver()     # saves the lessons, like the real app
        app.config.update(ENGINE=self.engine, TESTING=True)
        self.teacher = app.test_client()
        self.teacher.post("/login", data={"email": TEACHER, "password": password(TEACHER)})
        self.hod = app.test_client()
        self.hod.post("/login", data={"email": ADMIN, "password": password(ADMIN)})

    def tearDown(self):
        if self.engine.running:
            self.engine.stop_session()
        app.config["SAVER"] = self.saved_saver
        hod_live.reset()
        config.DATABASE_PATH = self.saved
        self.folder.cleanup()

    def start_lesson(self, share=True):
        """Start the teacher's lesson. v1.4.0: it is available to the HoD by itself; share=False presses "Stop sharing"."""
        teacher = db.get_user_by_email(TEACHER)
        classes = db.list_classes(teacher["id"])
        response = self.teacher.post("/api/session/start", json={"class_id": classes[0]["id"]},
                                     headers={"X-Requested-With": "fetch"})
        self.assertEqual(response.status_code, 200, response.data)
        for _ in range(30):                              # the simulated classroom produces its first numbers
            if self.engine.snapshot()["stats"].get("total"):
                break
            time.sleep(0.2)
        if not share:
            self.assertEqual(self.teacher.post("/api/share", json={"on": False},
                                               headers={"X-Requested-With": "fetch"}).status_code, 200)
        return self.teacher.get("/api/live").get_json()["lesson"]["id"]


class TestHodLivePage(TwoDevices):
    def test_page_is_for_the_head_of_department_only(self):
        self.assertEqual(self.hod.get("/hod/live").status_code, 302)            # v1.4.0: a mode of the Live Monitor
        self.assertEqual(self.hod.get("/hod/live?session=1").status_code, 200)
        self.assertIn(self.teacher.get("/hod/live").status_code, (302, 403))
        self.assertIn(self.teacher.get("/api/hod/live").status_code, (302, 401, 403))

    def test_view_only_no_camera_no_controls(self):
        page = self.hod.get("/hod/live?session=1").data.decode()
        page = re.sub(r"<script.*?</script>", "", page, flags=re.S)    # all texts are also sent as window.I18N
        self.assertIn("live_class.js", self.hod.get("/hod/live?session=1").data.decode())
        # v1.3.1 Live class: the teacher's camera picture is shown (the same /video_feed), but never this device's
        # camera, no Start / Stop and no capture controls
        for forbidden in ("getUserMedia", "/api/session/", 'id="start-session"', 'id="stop-session"', "capture"):
            self.assertNotIn(forbidden, page, forbidden)
        with open(os.path.join(ROOT, "static", "js", "live_class.js"), encoding="utf-8") as f:
            script = f.read()
        code = "\n".join(line for line in script.splitlines() if not line.strip().startswith("//"))
        for forbidden in ("getUserMedia", "mediaDevices", "/api/session/", "/api/capture"):
            self.assertNotIn(forbidden, code, forbidden)
        self.assertIn("/video_feed", code)

    def test_button_on_the_department_dashboard(self):
        page = self.hod.get("/records/department-week").data.decode()
        self.assertIn('href="/live?mode=watch"', page)

    def test_no_class_running(self):
        self.assertEqual(self.hod.get("/api/hod/live").get_json()["classes"], [])


class TestTwoDevicesLive(TwoDevices):
    def test_running_class_is_listed_and_viewed_with_class_numbers_only(self):
        lesson = self.start_lesson()
        classes = self.hod.get("/api/hod/live").get_json()["classes"]
        self.assertEqual([c["session_id"] for c in classes], [lesson])
        view = self.hod.get(f"/api/hod/live?session={lesson}").get_json()
        self.assertTrue(view["running"])
        for key in ("stats", "history", "alerts", "active_alert", "elapsed_s", "class_name", "started"):
            self.assertIn(key, view)
        self.assertNotIn("students", view)                    # no student list, no IDs
        self.assertEqual(set(view["camera"]), {"connected", "fps", "resolution"})   # v1.3.1: camera state only
        self.assertEqual(view["stats"]["total"], self.engine.snapshot()["stats"]["total"])

    def test_viewing_notice_appears_and_disappears(self):
        lesson = self.start_lesson()
        self.assertFalse(self.teacher.get("/api/live").get_json()["hod_viewing"])
        self.hod.get(f"/api/hod/live?session={lesson}")
        self.assertTrue(self.teacher.get("/api/live").get_json()["hod_viewing"])
        self.hod.post("/api/hod/leave", json={"session": lesson}, headers={"X-Requested-With": "fetch"})
        self.assertFalse(self.teacher.get("/api/live").get_json()["hod_viewing"])

    def test_viewing_notice_expires_when_the_page_stops_asking(self):
        hod_live.seen(7, 1, now=1000.0)
        self.assertTrue(hod_live.viewing(7, now=1000.0 + hod_live.VIEW_SECONDS - 1))
        self.assertFalse(hod_live.viewing(7, now=1000.0 + hod_live.VIEW_SECONDS + 1))

    def test_lesson_end_reaches_the_hod_with_the_report(self):
        lesson = self.start_lesson()
        self.hod.get(f"/api/hod/live?session={lesson}")
        self.teacher.post("/api/session/stop", json={}, headers={"X-Requested-With": "fetch"})
        view = self.hod.get(f"/api/hod/live?session={lesson}").get_json()
        self.assertFalse(view["running"])
        self.assertTrue(view["ended"])
        self.assertEqual(view["report_url"], f"/report/{lesson}")
        # (the report page itself shows real lessons only - this test lesson is simulated; see test_lesson_report)
        self.assertEqual(self.hod.get("/api/hod/live").get_json()["classes"], [])

    def test_hod_cannot_start_or_stop_from_the_view(self):
        # the view itself has no controls; the API rules for lessons are unchanged (tested elsewhere)
        lesson = self.start_lesson()
        view = self.hod.get(f"/api/hod/live?session={lesson}").get_json()
        self.assertNotIn("may_control", view)


class TestBannerAndLan(unittest.TestCase):
    def test_banner_setting(self):
        self.assertTrue(isinstance(config.SHOW_DEFAULT_PASSWORD_BANNER, bool))
        with mock.patch.object(config, "SHOW_DEFAULT_PASSWORD_BANNER", False):
            self.assertFalse(app_module.default_password_banner({"id": 1}))

    def test_lan_only_with_the_presentation_launcher(self):
        with mock.patch.object(db, "get_lan_mode", return_value=True):
            with mock.patch.dict(os.environ, {"SMART_CLASSROOM_LAN": "0"}):
                self.assertFalse(app_module.lan_mode_on())
        with mock.patch.object(db, "get_lan_mode", return_value=False):
            with mock.patch.dict(os.environ, {"SMART_CLASSROOM_LAN": "1"}):
                self.assertTrue(app_module.lan_mode_on())
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("SMART_CLASSROOM_LAN", None)
                self.assertEqual(app_module.lan_mode_on(), bool(config.ALLOW_PHONE_ACCESS))


class TestDeleteDemoData(TwoDevices):
    def test_only_in_the_presentation_edition(self):
        with mock.patch.object(config, "PRESENTATION_DATABASE", False):
            r = self.hod.post("/api/presentation/clear", json={"confirm": "DELETE"}, headers={"X-Requested-With": "fetch"})
            self.assertEqual(r.status_code, 403)

    def test_teacher_cannot(self):
        with mock.patch.object(config, "PRESENTATION_DATABASE", True):
            r = self.teacher.post("/api/presentation/clear", json={"confirm": "DELETE"},
                                  headers={"X-Requested-With": "fetch"})
            self.assertIn(r.status_code, (302, 401, 403))

    def test_needs_confirmation_and_no_running_lesson(self):
        lesson = self.start_lesson()
        with mock.patch.object(config, "PRESENTATION_DATABASE", True):
            r = self.hod.post("/api/presentation/clear", json={"confirm": "DELETE"}, headers={"X-Requested-With": "fetch"})
            self.assertEqual(r.status_code, 409)                 # a lesson is running
            self.teacher.post("/api/session/stop", json={}, headers={"X-Requested-With": "fetch"})
            r = self.hod.post("/api/presentation/clear", json={}, headers={"X-Requested-With": "fetch"})
            self.assertEqual(r.status_code, 400)                 # no confirmation
            self.assertIsNotNone(db.get_session(lesson))

    def test_deletes_lessons_keeps_accounts_and_settings(self):
        self.start_lesson()
        time.sleep(1.5)
        self.teacher.post("/api/session/stop", json={}, headers={"X-Requested-With": "fetch"})
        users_before = len(db.list_users())
        settings_before = db.get_settings()
        with mock.patch.object(config, "PRESENTATION_DATABASE", True):
            r = self.hod.post("/api/presentation/clear", json={"confirm": "DELETE"}, headers={"X-Requested-With": "fetch"})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertGreaterEqual(r.get_json()["lessons"], 1)
        self.assertEqual(db.list_sessions(), [])
        self.assertEqual(len(db.list_users()), users_before)
        self.assertEqual(db.get_settings(), settings_before)
        with db.connect() as c:
            tables = [row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
            for table in tables:
                columns = [row[1] for row in c.execute(f"PRAGMA table_info({table})")]
                if "session_id" in columns:
                    self.assertEqual(c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0, table)

    def test_health_page_shows_the_button_only_in_the_presentation_edition(self):
        with mock.patch.object(config, "PRESENTATION_DATABASE", True):
            self.assertIn('id="demo-delete"', self.hod.get("/health").data.decode())
        with mock.patch.object(config, "PRESENTATION_DATABASE", False):
            self.assertNotIn('id="demo-delete"', self.hod.get("/health").data.decode())


if __name__ == "__main__":
    unittest.main()
