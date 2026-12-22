# v1.4.3: Manage teachers and classes - the whole way, on the laptop and from a LAN device (iPad / phone):
#  add a teacher -> add or assign classes (several per teacher, several teachers per class) -> the teacher sees
#  them in Start lesson and the lesson is saved under THEM -> edit / remove / delete; Capture permission per class;
#  a sign-in that ended gives a sentence (not an empty box); look-alike email characters from iPad keyboards.
# Run from the project folder:  python -m unittest tests.test_manage_classes -v

import sqlite3
import time
import unittest
from unittest import mock

import config
from app import app
from database import db, migrations
from tests.test_capture_database import FETCH, HEAD, TEACHER, DatabaseTestCase
from tests.test_capture_flow import FakeCameraEngine
from web.history import SessionSaver
from web.security import login_limiter

LAN = {"REMOTE_ADDR": "192.168.1.50"}             # an iPad / phone on the same Wi-Fi
NEW = {"name": "Arzhen Test", "email": "arzhen.test7@uni.edu", "password": "Arzhen-pass-77", "role": "Teacher"}


class ManageCase(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        app.config["TESTING"] = True
        app.config["LAN_ALLOWED"] = True
        self.addCleanup(app.config.pop, "LAN_ALLOWED", None)
        login_limiter.failures.clear()
        self.engine = FakeCameraEngine()
        self.engine.listener = SessionSaver()
        app.config["ENGINE"] = self.engine
        self.addCleanup(self.engine.stop_session)
        db.save_settings({**db.get_settings(), "students_informed": True})

    def client(self, account, where=None):
        client = app.test_client()
        if where:
            client.environ_base.update(where)
        client.post("/login", data={"email": account["email"], "password": account["password"]})
        return client

    def post(self, client, url, body=None):
        answer = client.post(url, headers=FETCH, json=body or {})
        return answer.status_code, answer.get_json()

    def add_teacher(self, head, account=NEW):
        code, answer = self.post(head, "/api/users", account)
        self.assertEqual(code, 200, answer)
        return answer["user_id"]

    def start(self, client, class_id, capture=False):
        return self.post(client, "/api/session/start", {"class_id": class_id, "capture": capture})


class TestSchema(ManageCase):
    def test_version_4_keeps_every_class_with_its_teacher_once(self):
        with db.connect() as c:
            self.assertEqual(migrations.version(c), 4)
            links = c.execute("SELECT class_id, teacher_id FROM class_teachers").fetchall()
            classes = c.execute("SELECT id, teacher_id FROM classes").fetchall()
        self.assertEqual(sorted(map(tuple, links)), sorted(map(tuple, classes)))

    def test_a_removed_assignment_does_not_come_back_at_the_next_start(self):
        teacher = db.get_user_by_email(TEACHER["email"])
        class_id = db.list_classes(teacher["id"])[0]["id"]
        db.unassign_class(class_id, teacher["id"])
        db.init_db()                                  # the next start of the dashboard
        self.assertEqual(db.list_classes(teacher["id"]), [])
        self.assertEqual(len(db.list_classes()), 1)   # no second Demo Class was made

    def test_old_database_is_upgraded_and_keeps_its_classes(self):
        with db.connect() as c:                       # make it look like version 3
            migrations.rollback_step(c, 4)
        with db.connect() as c:
            self.assertEqual(migrations.version(c), 3)
            self.assertNotIn("deleted_at", {r[1] for r in c.execute("PRAGMA table_info(users)")})
        db.init_db()
        teacher = db.get_user_by_email(TEACHER["email"])
        self.assertEqual([c["course_code"] for c in db.list_classes(teacher["id"])], ["DEMO101"])


class TestAddAndAssign(ManageCase):
    def test_new_teacher_is_at_once_in_the_lists_and_can_start_a_lesson(self):
        for where in (None, LAN):                     # the laptop AND an iPad on the Wi-Fi
            with self.subTest(where=where):
                head = self.client(HEAD, where)
                account = {**NEW, "email": f"t{len(db.list_users())}@uni.edu"}
                user_id = self.add_teacher(head, account)
                page = head.get("/manage").data.decode()
                self.assertIn(f'<option value="{user_id}">', page.split('id="c-teacher"')[1].split("</select>")[0])
                self.assertIn(f'data-edit-user="{user_id}"', page)
                code, answer = self.post(head, "/api/classes", {"teacher_id": user_id, "course_code": f"NEW{user_id}",
                                                                "course_name": "New course", "room": "Lab 7"})
                self.assertEqual(code, 200, answer)
                teacher = self.client(account, where)
                classes = db.list_classes(user_id)
                start_list = teacher.get("/api/classes").get_json()                 # the Start lesson list
                self.assertEqual([c["label"] for c in start_list], [f"NEW{user_id} · New course"])
                self.assertEqual([c["course_code"] for c in classes], [f"NEW{user_id}"])
                if where is None:                     # only the laptop may start the camera
                    code, answer = self.start(teacher, answer["class_id"])
                    self.assertEqual(code, 200, answer)
                    self.assertEqual(self.engine.session_meta["teacher_id"], user_id)
                    self.engine.stop_session()

    def test_one_class_many_teachers_and_many_classes_one_teacher(self):
        head = self.client(HEAD)
        a, b = self.add_teacher(head), self.add_teacher(head, {**NEW, "email": "second@uni.edu", "name": "Second"})
        ids = [self.post(head, "/api/classes", {"teacher_id": a, "course_code": code, "course_name": "Course"})[1]["class_id"]
               for code in ("C1", "C2")]
        code, answer = self.post(head, f"/api/classes/{ids[0]}/teachers", {"teacher_id": b, "assigned": True})
        self.assertEqual(code, 200, answer)
        self.assertEqual(sorted(c["course_code"] for c in db.list_classes(a)), ["C1", "C2"])
        self.assertEqual([c["course_code"] for c in db.list_classes(b)], ["C1"])
        self.assertEqual(len([c for c in db.list_classes() if c["course_code"] == "C1"]), 1)   # one class, not two
        # assigning twice changes nothing
        self.post(head, f"/api/classes/{ids[0]}/teachers", {"teacher_id": b, "assigned": True})
        self.assertEqual(len(db.list_classes(b)), 1)
        # B's lesson of C1 is saved under B, A's under A
        for teacher_id, account in ((b, {**NEW, "email": "second@uni.edu"}), (a, NEW)):
            client = self.client(account)
            code, answer = self.start(client, ids[0])
            self.assertEqual(code, 200, answer)
            lesson = self.engine.session_meta
            self.assertEqual((lesson["teacher_id"], lesson["class_id"]), (teacher_id, ids[0]))
            self.engine.stop_session()

    def test_a_class_is_never_made_twice(self):
        head = self.client(HEAD)
        a = self.add_teacher(head)
        self.post(head, "/api/classes", {"teacher_id": a, "course_code": "CS5216x", "course_name": "AI"})
        code, answer = self.post(head, "/api/classes", {"teacher_id": a, "course_code": " cs5216X ", "course_name": "AI"})
        self.assertEqual(code, 400)
        self.assertIn("already exists", answer["message"])
        self.assertEqual(len([c for c in db.list_classes() if c["course_code"].lower() == "cs5216x"]), 1)

    def test_only_teachers_get_classes(self):
        head = self.client(HEAD)
        viewer = self.add_teacher(head, {**NEW, "email": "viewer2@uni.edu", "role": "Viewer"})
        admin_id = db.get_user_by_email(HEAD["email"])["id"]
        for teacher_id in (viewer, admin_id, 999, "x"):
            code, _ = self.post(head, "/api/classes", {"teacher_id": teacher_id, "course_code": "Z1", "course_name": "Z"})
            self.assertEqual(code, 400, teacher_id)

    def test_duplicate_accounts_are_refused(self):
        head = self.client(HEAD)
        self.add_teacher(head)
        for email in (NEW["email"].upper(), " " + NEW["email"] + " ", NEW["email"].replace("7", "\u0667")):
            code, answer = self.post(head, "/api/users", {**NEW, "email": email})
            self.assertEqual(code, 400, email)
            self.assertIn("already exists", answer["message"])
        self.assertEqual(len([u for u in db.list_users() if u["email"] == NEW["email"]]), 1)

    def test_teachers_and_viewers_cannot_manage(self):
        head = self.client(HEAD)
        self.add_teacher(head)
        teacher = self.client(NEW)
        for url in ("/api/users", "/api/classes", "/api/classes/1", "/api/classes/1/teachers", "/api/users/1",
                    "/api/users/1/delete"):
            self.assertEqual(teacher.post(url, headers=FETCH, json={}).status_code, 403, url)


class TestEditRemoveDelete(ManageCase):
    def setUp(self):
        super().setUp()
        self.head = self.client(HEAD)
        self.teacher_id = self.add_teacher(self.head)
        self.class_id = self.post(self.head, "/api/classes", {"teacher_id": self.teacher_id, "course_code": "ED1",
                                                              "course_name": "Editing"})[1]["class_id"]

    def test_edit_name_email_and_class(self):
        code, answer = self.post(self.head, f"/api/users/{self.teacher_id}", {"name": "Arzhen M", "email": "Arzhen.M@uni.edu"})
        self.assertEqual(code, 200, answer)
        self.assertEqual(db.get_user(self.teacher_id)["email"], "arzhen.m@uni.edu")
        self.assertIsNotNone(db.check_login("arzhen.m@uni.edu", NEW["password"]))     # same account, same password
        code, _ = self.post(self.head, f"/api/users/{self.teacher_id}", {"name": "X", "email": TEACHER["email"]})
        self.assertEqual(code, 400)                                               # email of another account
        code, answer = self.post(self.head, f"/api/classes/{self.class_id}",
                                 {"course_code": "ED2", "course_name": "Edited", "room": "Lab 2"})
        self.assertEqual(code, 200, answer)
        self.assertEqual(db.get_class(self.class_id)["course_name"], "Edited")
        code, _ = self.post(self.head, f"/api/classes/{self.class_id}", {"course_code": "DEMO101", "course_name": "x"})
        self.assertEqual(code, 400)                                               # code of another class

    def test_removing_a_class_keeps_the_class_and_its_lessons(self):
        teacher = self.client(NEW)
        self.start(teacher, self.class_id)
        lesson = self.engine.session_meta
        self.engine.stop_session()
        code, answer = self.post(self.head, f"/api/classes/{self.class_id}/teachers",
                                 {"teacher_id": self.teacher_id, "assigned": False})
        self.assertEqual(code, 200, answer)
        self.assertEqual(db.list_classes(self.teacher_id), [])
        self.assertIsNotNone(db.get_class(self.class_id))
        with db.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM sessions WHERE class_id = ? AND teacher_id = ?",
                                       (self.class_id, self.teacher_id)).fetchone()[0], 1)
        self.assertIn("ED1", self.head.get("/manage").data.decode())               # under "Classes without a teacher"
        code, answer = self.start(teacher, self.class_id)                          # no longer allowed
        self.assertEqual(code, 400)
        self.assertEqual(lesson["class_id"], self.class_id)

    def test_delete_account(self):
        teacher = self.client(NEW)
        self.start(teacher, self.class_id)
        code, answer = self.post(self.head, f"/api/users/{self.teacher_id}/delete")
        self.assertEqual(code, 409, answer)                                        # not while teaching
        self.engine.stop_session()
        code, answer = self.post(self.head, f"/api/users/{self.teacher_id}/delete")
        self.assertEqual(code, 200, answer)
        # the open sign-in ended at once, signing in again is refused
        self.assertEqual(teacher.get("/live").status_code, 302)
        self.assertEqual(teacher.post("/api/session/start", headers=FETCH, json={}).status_code, 401)
        self.assertIsNone(db.check_login(NEW["email"], NEW["password"]))
        self.assertNotIn(NEW["email"], [u["email"] for u in db.list_users()])
        # history kept: the lesson still has its teacher and class; the class stays
        with db.connect() as c:
            row = c.execute("SELECT s.class_id, u.name FROM sessions s JOIN users u ON u.id = s.teacher_id "
                            "WHERE s.teacher_id = ?", (self.teacher_id,)).fetchone()
        self.assertEqual((row["class_id"], row["name"]), (self.class_id, NEW["name"]))
        self.assertIsNotNone(db.get_class(self.class_id))
        # the email is free again for a new account
        self.assertEqual(self.post(self.head, "/api/users", NEW)[0], 200)

    def test_administrators_and_self_cannot_be_deleted(self):
        admin_id = db.get_user_by_email(HEAD["email"])["id"]
        code, answer = self.post(self.head, f"/api/users/{admin_id}/delete")
        self.assertEqual(code, 403)
        self.assertIsNotNone(db.check_login(HEAD["email"], HEAD["password"]))

    def test_viewer_can_be_deleted(self):
        viewer = self.add_teacher(self.head, {**NEW, "email": "viewer3@uni.edu", "role": "Viewer"})
        self.assertEqual(self.post(self.head, f"/api/users/{viewer}/delete")[0], 200)
        self.assertTrue(db.is_deleted(db.get_user(viewer)))

    def test_all_of_it_works_from_an_ipad_on_the_wifi(self):
        ipad = self.client(HEAD, LAN)
        self.assertEqual(self.post(ipad, f"/api/users/{self.teacher_id}", {"name": "From iPad", "email": NEW["email"]})[0], 200)
        self.assertEqual(self.post(ipad, f"/api/classes/{self.class_id}", {"course_code": "IP1", "course_name": "iPad"})[0], 200)
        other = self.post(ipad, "/api/classes", {"teacher_id": self.teacher_id, "course_code": "IP2", "course_name": "x"})[1]
        self.assertEqual(self.post(ipad, f"/api/classes/{other['class_id']}/teachers",
                                   {"teacher_id": self.teacher_id, "assigned": False})[0], 200)
        self.assertEqual(self.post(ipad, f"/api/capture/class/{self.class_id}", {"allowed": True})[0], 200)
        self.assertTrue(db.class_capture_allowed(self.class_id))
        # the camera stays on the laptop only (unchanged)
        self.assertEqual(ipad.post("/api/session/start", headers=FETCH, json={}).status_code, 403)
        self.assertEqual(ipad.post("/api/camera/test", headers=FETCH, json={}).status_code, 403)


class TestTeacherOnAnotherDevice(ManageCase):
    def test_teacher_on_the_wifi_sees_classes_and_reports_but_not_the_camera(self):
        head = self.client(HEAD)
        teacher_id = self.add_teacher(head)
        class_id = self.post(head, "/api/classes", {"teacher_id": teacher_id, "course_code": "RM1", "course_name": "R"})[1]["class_id"]
        laptop = self.client(NEW)
        self.assertEqual(self.start(laptop, class_id)[0], 200)                      # on the laptop: works
        self.engine.stop_session()
        ipad = self.client(NEW, LAN)
        self.assertEqual([c["id"] for c in ipad.get("/api/classes").get_json()], [class_id])
        for page in ("/live", "/records", "/records/my-week", "/alerts"):
            self.assertEqual(ipad.get(page).status_code, 200, page)
        for url in ("/api/session/start", "/api/session/stop", "/api/capture/pause", "/api/camera/test"):
            code, answer = self.post(ipad, url, {"class_id": class_id})
            self.assertEqual(code, 403, url)
            self.assertIn("only on the laptop", answer["message"])
        self.assertFalse(self.engine.running)


class TestCapturePermission(ManageCase):
    def test_capture_for_a_new_class_needs_every_gate(self):
        head = self.client(HEAD)
        teacher_id = self.add_teacher(head)
        class_id = self.post(head, "/api/classes", {"teacher_id": teacher_id, "course_code": "CAP1", "course_name": "C"})[1]["class_id"]
        self.assertFalse(db.class_capture_allowed(class_id))                       # never on by itself
        teacher = self.client(NEW)
        with mock.patch.object(config, "CAPTURE_CRITICAL", True):
            self.start(teacher, class_id, capture=True)
            self.assertFalse(self.engine.session_meta["capture_chosen"])           # class not allowed yet
            self.engine.stop_session()
            self.assertEqual(self.post(head, f"/api/capture/class/{class_id}", {"allowed": True})[0], 200)
            self.start(teacher, class_id, capture=True)
            meta = self.engine.session_meta
            self.assertTrue(meta["class_allowed"] and meta["capture_chosen"])
            self.assertEqual(meta["teacher_id"], teacher_id)
            self.engine.stop_session()
            self.start(teacher, class_id, capture=False)                           # the lecturer did not choose it
            self.assertFalse(self.engine.session_meta["capture_chosen"])
            self.engine.stop_session()
        with mock.patch.object(config, "CAPTURE_CRITICAL", False):                 # main switch off
            self.start(teacher, class_id, capture=True)
            self.assertFalse(self.engine.session_meta["capture_chosen"])

    def test_students_informed_is_still_required(self):
        head = self.client(HEAD)
        teacher_id = self.add_teacher(head)
        class_id = self.post(head, "/api/classes", {"teacher_id": teacher_id, "course_code": "INF", "course_name": "C"})[1]["class_id"]
        db.save_settings({**db.get_settings(), "students_informed": False})
        with mock.patch.object(config, "REQUIRE_STUDENTS_INFORMED", True):
            code, answer = self.start(self.client(NEW), class_id)
        self.assertEqual(code, 400)
        self.assertIn("inform the students", answer["message"])


class TestSignInAndEmail(ManageCase):
    def test_an_ended_sign_in_gives_a_sentence(self):
        head = self.client(HEAD)
        with head.session_transaction() as s:
            s["last_seen"] = time.time() - (config.IDLE_TIMEOUT_MINUTES + 1) * 60
        code, answer = self.post(head, "/api/users", NEW)
        self.assertEqual(code, 401)
        self.assertTrue(answer["signed_out"])
        self.assertIn("sign in again", answer["message"])
        self.assertIsNone(db.get_user_by_email(NEW["email"]))

    def test_look_alike_characters_from_an_ipad_keyboard(self):
        self.add_teacher(self.client(HEAD))
        typed = ["\u200f" + NEW["email"].replace("7", "\u0667"),              # Arabic-Indic 7 + direction mark
                 NEW["email"].replace("@", "\uff20"),                          # full-width @
                 " " + NEW["email"].upper().replace(".", "\u06d4", 1) + "\u00a0"]  # capitals, Arabic full stop, nbsp
        for email in typed:
            for where in (None, LAN):
                with self.subTest(email=repr(email), where=where):
                    client = app.test_client()
                    if where:
                        client.environ_base.update(where)
                    answer = client.post("/login", data={"email": email, "password": NEW["password"]})
                    self.assertEqual(answer.status_code, 302)
                    self.assertTrue(answer.headers["Location"].endswith("/live"))

    def test_not_an_email_gets_a_clear_message_and_no_lock(self):
        client = app.test_client()
        for _ in range(8):
            page = client.post("/login", data={"email": "arzhen", "password": "x"}).data.decode()
        self.assertIn("not a valid email address", page.split("window.I18N")[0])
        self.assertEqual(login_limiter.seconds_locked("arzhen", "127.0.0.1"), 0)

    def test_every_role_signs_in_on_the_laptop_and_the_wifi(self):
        viewer = {**NEW, "email": "viewer4@uni.edu", "role": "Viewer"}
        head = self.client(HEAD)
        self.add_teacher(head)
        self.add_teacher(head, viewer)
        for account, home in ((HEAD, "/records/department-week"), (TEACHER, "/live"), (NEW, "/live"), (viewer, "/records")):
            for where in (None, LAN):
                with self.subTest(account=account["email"], where=where):
                    client = app.test_client()
                    if where:
                        client.environ_base.update(where)
                    answer = client.post("/login", data={"email": account["email"], "password": account["password"]})
                    self.assertTrue(answer.headers.get("Location", "").endswith(home), answer.status_code)
                    self.assertEqual(client.get(home).status_code, 200)

    def test_saved_emails_follow_the_browser_rule(self):
        code, answer = self.post(self.client(HEAD), "/api/users", {**NEW, "email": "arzhen@"})
        self.assertEqual(code, 400)
        self.assertTrue(all(db.valid_email(u["email"]) for u in db.list_users()))


class TestTeacherSeesOnlyOwn(ManageCase):
    def test_a_second_teacher_of_the_class_sees_only_their_own_lessons(self):
        head = self.client(HEAD)
        a = self.add_teacher(head)
        b = self.add_teacher(head, {**NEW, "email": "b@uni.edu", "name": "B"})
        class_id = self.post(head, "/api/classes", {"teacher_id": a, "course_code": "SH1", "course_name": "Shared"})[1]["class_id"]
        self.post(head, f"/api/classes/{class_id}/teachers", {"teacher_id": b, "assigned": True})
        client_a = self.client(NEW)
        self.start(client_a, class_id)
        lesson_a = self.engine.session_meta
        self.engine.stop_session()
        with db.connect() as c:
            lesson_id = c.execute("SELECT MAX(id) FROM sessions WHERE teacher_id = ?", (a,)).fetchone()[0]
        client_b = self.client({**NEW, "email": "b@uni.edu"})
        self.assertIn(client_b.get(f"/report/{lesson_id}").status_code, (403, 404))
        self.assertEqual(client_a.get(f"/report/{lesson_id}").status_code, 200)
        self.assertEqual(lesson_a["teacher_id"], a)


if __name__ == "__main__":
    unittest.main()
