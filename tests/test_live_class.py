# v1.3.1 (A5): Head of Department "Live class" and the rules for other devices.
#   - the admin menu has "Watch Live Class" (v1.4.0): the running classes to choose from ("No live class right now"
#     otherwise); eligible lessons are there by themselves, the teacher can stop sharing one
#   - the head of department may teach on the laptop (start / stop their own lesson) but from another device only
#     watches: camera and Start / Stop requests are refused on the server and logged
#   - switching LAN mode off refuses other devices at once
# Run from the project folder:  python -m unittest tests.test_live_class -v

import os
import time
import unittest
from unittest import mock

import app as app_module
from app import app
from tests.test_hod_live import ADMIN, TEACHER, TwoDevices, password
from database import db
from web import hod_live

FETCH = {"X-Requested-With": "fetch"}
PHONE = {"REMOTE_ADDR": "192.168.1.77"}           # a device on the Wi-Fi


class Devices(TwoDevices):
    def setUp(self):
        super().setUp()
        self.saved_lan = (app.config.get("LAN_LISTENING"), app.config.get("LAN_ALLOWED"))
        app.config["LAN_LISTENING"] = app.config["LAN_ALLOWED"] = True
        self.phone = app.test_client()
        self.phone.environ_base.update(PHONE)
        self.phone.post("/login", data={"email": ADMIN, "password": password(ADMIN)})

    def tearDown(self):
        for key, value in zip(("LAN_LISTENING", "LAN_ALLOWED"), self.saved_lan):
            if value is None:
                app.config.pop(key, None)              # was not set before this test: leave no trace
            else:
                app.config[key] = value
        super().tearDown()

    def log_lines(self):
        path = os.path.join(os.path.dirname(os.path.abspath(app_module.config.DATABASE_PATH)),
                            app_module.REFUSED_LOG_NAME)
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as f:
            return f.read().splitlines()


class TestMenuAndPage(Devices):
    def test_watch_live_class_is_a_mode_of_the_live_monitor(self):
        """v1.4.0: fewer pages - the head of department's Live Monitor has the two modes; a teacher's has none."""
        self.assertEqual(self.hod.get("/hod/live").headers["Location"], "/live?mode=watch")
        page = self.hod.get("/live?mode=watch").data.decode()
        self.assertIn('id="head-modes" data-mode="watch"', page)
        self.assertIn('id="my-camera"', page)
        self.assertNotIn('id="head-modes"', self.teacher.get("/live").data.decode())

    def test_no_live_class_right_now(self):
        data = self.hod.get("/api/live").get_json()
        self.assertFalse(data["running"])
        self.assertTrue(data["watch"]["head"])

    def test_running_lesson_is_listed_and_opens_with_the_camera_picture(self):
        lesson = self.start_lesson()
        for device in (self.hod, self.phone):                     # the laptop and the phone on the Wi-Fi
            listed = device.get("/api/hod/live").get_json()["classes"]
            self.assertEqual([c["session_id"] for c in listed], [lesson])
            self.assertTrue(listed[0]["teacher"] and listed[0]["class_name"])
        page = self.hod.get(f"/hod/live?session={lesson}").data.decode()
        self.assertIn(f'data-session="{lesson}"', page)
        self.assertIn('id="hod-video"', page)
        self.assertIn('id="hod-mix"', page)
        # the phone (Head of Department on the Wi-Fi) gets the same lesson
        self.assertIn(f'data-session="{lesson}"', self.phone.get(f"/hod/live?session={lesson}").data.decode())
        self.assertTrue(self.phone.get(f"/api/hod/live?session={lesson}").get_json()["running"])


    def test_two_functions_for_the_admin_on_the_laptop_only_watching_on_a_phone(self):
        for path in ("/records/department-week", "/live?mode=camera"):
            self.assertIn('id="my-camera"', self.hod.get(path).data.decode(), path)
            self.assertNotIn('id="my-camera"', self.phone.get(path).data.decode(), path)
        self.assertIn('id="watch-live"', self.phone.get("/records/department-week").data.decode())
        self.assertIn('data-mode="watch"', self.phone.get("/live?mode=camera").data.decode())   # a phone only watches
        self.assertFalse(self.phone.get("/api/live").get_json()["watch"]["on_laptop"])
        self.assertTrue(self.hod.get("/api/live").get_json()["watch"]["on_laptop"])

    def test_watching_in_the_live_monitor(self):
        lesson = self.start_lesson()
        data = self.phone.get("/api/live").get_json()
        self.assertTrue(data["running"])
        self.assertFalse(data["watch"]["own_lesson"])
        self.assertEqual(data["stats"]["total"], self.teacher.get("/api/live").get_json()["stats"]["total"])
        self.assertTrue(self.teacher.get("/api/live").get_json()["hod_viewing"])         # the teacher is told
        self.assertEqual(self.phone.get("/video_feed").status_code, 200)
        # closing the viewer never stops the teacher's lesson
        self.phone.post("/api/hod/leave", json={"session": lesson}, headers=FETCH)
        self.assertFalse(self.teacher.get("/api/live").get_json()["hod_viewing"])
        self.assertTrue(self.engine.running)


class TestOtherDevicesOnlyWatch(Devices):
    def test_admin_phone_cannot_change_the_camera_in_settings(self):
        saved = db.get_settings()
        body = {"threshold": saved["threshold"], "trigger_seconds": saved["trigger_seconds"], "sound": False,
                "camera_source": "1", "name": "Administrator", "email": ADMIN}
        answer = self.phone.post("/api/settings", json=body, headers=FETCH)
        self.assertEqual(answer.status_code, 403)
        self.assertEqual(db.get_settings()["camera_source"], saved["camera_source"])
        body["camera_source"] = str(saved["camera_source"])       # everything else may still be saved from the phone
        self.assertEqual(self.phone.post("/api/settings", json=body, headers=FETCH).status_code, 200)

    def test_admin_phone_cannot_touch_a_teachers_lesson(self):
        self.start_lesson()
        for path, body in (("/api/session/stop", {}), ("/api/capture/pause", {"paused": True}),
                           ("/api/activity", {"activity": "quiz"}), ("/api/labels", {"show": False}),
                           ("/api/share", {"on": False}), ("/api/coach/quiet", {})):
            self.assertEqual(self.phone.post(path, json=body, headers=FETCH).status_code, 403, path)
        self.assertTrue(self.engine.running)
        self.assertEqual(self.engine.activity, "lecture")

    def test_admin_phone_cannot_start_stop_or_use_the_camera(self):
        teacher = db.get_user_by_email(TEACHER)
        class_id = db.list_classes(teacher["id"])[0]["id"]
        before = len(self.log_lines())
        for path, body in (("/api/session/start", {"class_id": class_id}), ("/api/session/stop", {}),
                           ("/api/camera/source", {"retry": True}), ("/api/camera/test", {}),
                           ("/api/camera/setup-check", {})):
            answer = self.phone.post(path, json=body, headers=FETCH)
            self.assertEqual(answer.status_code, 403, path)
            self.assertIn("only watch", answer.get_json()["message"])
        self.assertFalse(self.engine.running)
        lines = self.log_lines()[before:]
        self.assertEqual(len(lines), 5)
        self.assertTrue(all("192.168.1.77" in line for line in lines))

    def test_admin_on_the_laptop_can_teach_and_stop_own_lesson(self):
        teacher = db.get_user_by_email(TEACHER)
        class_id = db.list_classes(teacher["id"])[0]["id"]
        answer = self.hod.post("/api/session/start", json={"class_id": class_id}, headers=FETCH)
        self.assertEqual(answer.status_code, 200, answer.data)
        self.assertTrue(self.hod.get("/api/live").get_json()["lesson"]["may_control"])
        # other viewers see it the same way
        self.assertEqual(len(self.phone.get("/api/hod/live").get_json()["classes"]), 1)
        self.assertEqual(self.phone.post("/api/session/stop", headers=FETCH).status_code, 403)    # not from the phone
        self.assertEqual(self.hod.post("/api/session/stop", headers=FETCH).status_code, 200)
        self.assertFalse(self.engine.running)


class TestLanOffDisconnects(Devices):
    def test_switching_lan_off_refuses_other_devices_at_once(self):
        self.assertEqual(self.phone.get("/api/hod/live").status_code, 200)
        answer = self.hod.post("/api/lan", json={"on": False}, headers=FETCH)
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(self.phone.get("/api/hod/live").status_code, 403)       # next request: refused
        self.assertEqual(self.hod.get("/api/hod/live").status_code, 200)         # the laptop still works

    def test_stream_of_a_device_ends_when_lan_is_switched_off(self):
        self.start_lesson()
        stream = app_module.mjpeg_stream(self.engine, small=True)
        app.config["LAN_ALLOWED"] = False
        started = time.monotonic()
        self.assertEqual(list(stream), [])
        self.assertLess(time.monotonic() - started, 1.5)


class TestShareClassWithAdmin(Devices):
    """v1.4.0: an eligible lesson is available by itself; the teacher can stop sharing it and start again."""

    def test_available_without_pressing_share(self):
        lesson = self.start_lesson()                              # nobody pressed "Share class with admin"
        self.assertTrue(self.teacher.get("/api/live").get_json()["shared"])
        self.assertTrue(self.phone.get(f"/api/hod/live?session={lesson}").get_json()["running"])
        self.assertTrue(self.teacher.get("/api/live").get_json()["hod_viewing"])      # and the teacher is told

    def test_which_lessons_are_eligible(self):
        good = {"teacher_id": 1, "class_id": 2, "students_informed": True}
        self.assertTrue(hod_live.may_share_by_itself(good))
        self.assertFalse(hod_live.may_share_by_itself({**good, "students_informed": False}))
        self.assertFalse(hod_live.may_share_by_itself({**good, "class_id": None}))
        with mock.patch.object(app_module.config, "AUTO_SHARE_WITH_HEAD", False):
            self.assertFalse(hod_live.may_share_by_itself(good))

    def test_a_teachers_lesson_is_not_interrupted_by_the_admins_own_start(self):
        lesson = self.start_lesson()
        teacher = db.get_user_by_email(TEACHER)
        class_id = db.list_classes(teacher["id"])[0]["id"]
        answer = self.hod.post("/api/session/start", json={"class_id": class_id}, headers=FETCH)
        self.assertEqual(answer.status_code, 409)
        self.assertEqual(self.hod.post("/api/session/stop", headers=FETCH).status_code, 403)
        self.assertEqual(self.teacher.get("/api/live").get_json()["lesson"]["id"], lesson)

    def test_alert_status_word_of_the_page(self):
        """The page compares with "Active" - the word the engine sends (it always showed "Resolved" before)."""
        from core.engagement import Alert
        alert = Alert(1, 0, 1, {"low_share_pct": 50, "not_participating": 1, "total": 2})
        self.assertEqual(alert.status, "Active")
        with open(os.path.join(app_module.config.BASE_DIR, "static", "js", "live_class.js"), encoding="utf-8") as f:
            self.assertIn('a.status === "Active"', f.read())

    def test_only_the_teacher_sees_the_share_button(self):
        self.assertIn('id="share-btn"', self.teacher.get("/live").data.decode())
        self.assertNotIn('id="share-btn"', self.hod.get("/live").data.decode())   # the HoD watches, does not share

    def test_not_shared_means_no_live_class(self):
        lesson = self.start_lesson(share=False)
        self.assertFalse(self.teacher.get("/api/live").get_json()["shared"])
        self.assertEqual(self.hod.get("/api/hod/live").get_json()["classes"], [])
        view = self.hod.get(f"/api/hod/live?session={lesson}").get_json()
        self.assertFalse(view["running"])
        self.assertFalse(view["ended"])                                          # not "ended": just not shared
        self.assertNotIn("stats", view)
        live = self.hod.get("/api/live").get_json()                             # v1.4.0: the Live Monitor too
        self.assertTrue(live["not_shared"])
        self.assertFalse(live["running"])
        self.assertEqual((live["students"], live["stats"]["total"], live["history"], live["alerts"]), ([], 0, [], []))
        self.assertIsNone(live["coach"]["latest"])
        self.assertFalse(self.teacher.get("/api/live").get_json()["hod_viewing"])  # not watching what is not shared
        self.assertEqual(self.hod.get("/video_feed").status_code, 403)           # no camera picture either

    def test_share_on_then_stop_sharing(self):
        lesson = self.start_lesson(share=False)
        self.assertEqual(self.teacher.post("/api/share", json={"on": True}, headers=FETCH).status_code, 200)
        self.assertTrue(self.teacher.get("/api/live").get_json()["shared"])
        self.assertTrue(self.hod.get(f"/api/hod/live?session={lesson}").get_json()["running"])
        self.assertEqual(self.teacher.post("/api/share", json={"on": False}, headers=FETCH).status_code, 200)
        self.assertFalse(self.hod.get(f"/api/hod/live?session={lesson}").get_json()["running"])

    def test_only_the_lessons_teacher_can_share(self):
        self.start_lesson(share=False)
        self.assertEqual(self.hod.post("/api/share", json={"on": True}, headers=FETCH).status_code, 403)
        self.assertFalse(self.teacher.get("/api/live").get_json()["shared"])

    def test_share_needs_a_running_lesson(self):
        self.assertEqual(self.teacher.post("/api/share", json={"on": True}, headers=FETCH).status_code, 409)


if __name__ == "__main__":
    unittest.main()
