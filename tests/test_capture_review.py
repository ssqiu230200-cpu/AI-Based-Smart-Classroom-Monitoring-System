# Tests for Step 4 of "Critical emotion capture": the Review captures + Accepted cases pages.
#  - feature off: no pages, no sidebar link
#  - password asked again (every 15 min, and after 5 min without activity); wrong password refused
#  - a lecturer sees only own captures (403 for another teacher's); Viewer never; Accepted cases = head only
#  - photos blurred by default; "Show" is logged and watermarked; no-store; never online or on a phone
#  - Yes = accepted (photo kept), No = rejected (photo deleted at once), Delete now, Feedback given
#  - sidebar badge, Live Monitor chip link, lecturer-confirmed precision on Evaluation & Ethics
# Run from the project folder:  python -m unittest tests.test_capture_review -v

import time
import unittest
from unittest import mock

import cv2
import numpy as np

import config
from app import app
from core.capture import crop_face
from core.demo import DemoEngine
from tests.test_capture_database import FETCH, HEAD, TEACHER, DatabaseTestCase
from web import capture_store
from database import db
from web.security import login_limiter

VIEWER = {"email": "supervisor@uni.edu", "password": "viewer-pass-1", "role": "Viewer"}
OTHER = {"email": "other@uni.edu", "password": "other-pass-1", "role": "Teacher"}
FACE = crop_face(np.random.default_rng(3).integers(20, 230, (720, 1280, 3), dtype=np.uint8), (500, 200, 150, 150), 224, 60)
JPEG = cv2.imencode(".jpg", FACE, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()


def sharpness(jpeg):
    gray = cv2.cvtColor(cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR), cv2.COLOR_BGR2GRAY)
    return cv2.Laplacian(gray, cv2.CV_64F).var()


class ReviewTestCase(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(config, "CAPTURE_CRITICAL", True)
        patch.start()
        self.addCleanup(patch.stop)
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        login_limiter.failures.clear()
        db.create_user("Supervisor", VIEWER["email"], VIEWER["password"], "Viewer")
        other_id = db.create_user("Other Teacher", OTHER["email"], OTHER["password"], "Teacher")
        other_class = db.create_class(other_id, "IT200", "Networks")
        other_lesson = db.start_session(time.time(), "IT200", False, other_id, other_class, True)
        self.mine = capture_store.add_capture(self.lesson, 1, self.teacher["id"], "S03", "sad", 0.82, 2, JPEG, 7)
        self.theirs = capture_store.add_capture(other_lesson, other_class, other_id, "S05", "fear", 0.9, 3, JPEG, 7)

    def client(self, account, unlock=True, **environ):
        client = app.test_client()
        if environ:
            client.environ_base.update(environ)
        client.post("/login", data=account)
        if unlock:
            client.post("/review", data={"password": account["password"]})
        return client


class TestFeatureOff(ReviewTestCase):
    def test_no_pages_no_link(self):
        with mock.patch.object(config, "CAPTURE_CRITICAL", False):
            teacher = self.client(TEACHER, unlock=False)
            self.assertEqual(teacher.get("/review").status_code, 404)
            self.assertEqual(teacher.get(f"/captures/{self.mine}/photo").status_code, 404)
            self.assertNotIn('href="/review"', teacher.get("/live").data.decode())


class TestPasswordAgain(ReviewTestCase):
    def test_asked_before_the_page_opens(self):
        teacher = self.client(TEACHER, unlock=False)
        page = teacher.get("/review").data.decode()
        self.assertIn("Enter your password again", page)
        self.assertNotIn('class="card capture-card', page)
        self.assertEqual(teacher.get(f"/captures/{self.mine}/photo").status_code, 403)
        wrong = teacher.post("/review", data={"password": "nope"}).data.decode()
        self.assertIn("Wrong password. Please try again.", wrong)
        teacher.post("/review", data={"password": TEACHER["password"]})
        self.assertIn(f'data-id="{self.mine}"', teacher.get("/review").data.decode())

    def test_after_15_minutes_or_5_idle_minutes(self):
        for key, minutes in (("capture_auth_at", 16), ("capture_seen_at", 6)):
            teacher = self.client(TEACHER)
            with teacher.session_transaction() as session:
                session[key] = time.time() - minutes * 60
            self.assertIn("Enter your password again", teacher.get("/review").data.decode(), key)
            answer = teacher.post(f"/api/captures/{self.mine}/review", headers=FETCH, json={"answer": "yes"})
            self.assertEqual(answer.status_code, 403, key)
            self.assertTrue(answer.get_json()["locked"])


class TestWhoSeesWhat(ReviewTestCase):
    def test_lecturer_sees_only_own_captures(self):
        teacher = self.client(TEACHER)
        page = teacher.get("/review").data.decode()
        self.assertIn(f'data-id="{self.mine}"', page)
        self.assertNotIn(f'data-id="{self.theirs}"', page)
        self.assertEqual(teacher.get(f"/captures/{self.theirs}/photo").status_code, 403)
        for action in ("review", "delete"):
            self.assertEqual(teacher.post(f"/api/captures/{self.theirs}/{action}", headers=FETCH,
                                          json={"answer": "no"}).status_code, 403)
        self.assertEqual(capture_store.get_capture(self.theirs)["status"], "pending")

    def test_head_of_department_sees_all_and_accepted_cases(self):
        # The head of department sees counts + the status of every capture; a PENDING photo never (lecturer only)
        head = self.client(HEAD)
        page = head.get("/review").data.decode()
        self.assertIn('id="class-counts"', page)
        self.assertIn('id="capture-status"', page)
        self.assertIn("IT200", page)
        self.assertNotIn('class="card capture-card', page)          # no Yes / No cards for the head of department
        self.assertNotIn("/photo", page)
        self.assertEqual(head.get(f"/captures/{self.mine}/photo").status_code, 403)
        self.assertIn("/review", head.get("/accepted").headers["Location"])        # merged into Review (11-24)
        self.assertEqual(self.client(TEACHER).get("/accepted").status_code, 403)

    def test_viewer_never(self):
        viewer = self.client(VIEWER, unlock=False)
        self.assertEqual(viewer.get("/review").status_code, 403)
        self.assertEqual(viewer.get(f"/captures/{self.mine}/photo").status_code, 403)
        self.assertNotIn('href="/review"', viewer.get("/live").data.decode())


class TestPhotos(ReviewTestCase):
    def test_blurred_by_default_and_not_logged(self):
        answer = self.client(TEACHER).get(f"/captures/{self.mine}/photo")
        self.assertEqual(answer.mimetype, "image/jpeg")
        self.assertIn("no-store", answer.headers["Cache-Control"])
        self.assertLess(sharpness(answer.data), sharpness(JPEG) / 20)          # nobody can recognise it
        self.assertEqual(capture_store.audit_log(self.mine), [])

    def test_show_is_logged_and_watermarked(self):
        answer = self.client(TEACHER).get(f"/captures/{self.mine}/photo?show=1")
        self.assertIn("no-store", answer.headers["Cache-Control"])
        self.assertEqual(answer.headers["Content-Disposition"], "inline")
        self.assertNotEqual(answer.data, JPEG)                                  # the watermark is in it
        self.assertEqual([r["action"] for r in capture_store.audit_log(self.mine)], ["view"])
        self.assertTrue(capture_store.verify_audit_log()["ok"])

    def test_never_on_a_phone_or_online(self):
        phone = self.client(TEACHER, REMOTE_ADDR="192.168.1.20")
        self.assertEqual(phone.get(f"/captures/{self.mine}/photo").status_code, 403)
        page = phone.get("/review").data.decode()
        self.assertIn("Photos can only be reviewed on the classroom computer.", page)
        self.assertNotIn("<img src=\"/captures/", page)
        teacher = self.client(TEACHER)
        with mock.patch.object(config, "ONLINE_MODE", True):
            online = teacher.get(f"/captures/{self.mine}/photo?show=1", headers={"Cf-Ray": "test"})
        self.assertEqual(online.status_code, 403)
        self.assertEqual(capture_store.audit_log(self.mine), [])

    def test_page_protects_the_photos(self):
        page = self.client(TEACHER).get("/review").data.decode()
        self.assertIn('class="capture-photo protected"', page)
        self.assertIn('draggable="false"', page)
        self.assertIn("For student support and feedback only — not for marks or discipline.", page)


class TestAnswers(ReviewTestCase):
    def answer(self, client, capture_id, value):
        return client.post(f"/api/captures/{capture_id}/review", headers=FETCH, json={"answer": value})

    def test_yes_keeps_the_photo(self):
        teacher = self.client(TEACHER)
        self.assertEqual(self.answer(teacher, self.mine, "yes").get_json()["status"], "accepted")
        row = capture_store.get_capture(self.mine)
        self.assertEqual((row["status"], row["has_photo"], row["reviewed_by"]), ("accepted", 1, self.teacher["id"]))
        self.assertEqual(self.answer(teacher, self.mine, "no").status_code, 409)          # only once

    def test_no_deletes_the_photo_at_once(self):
        self.assertEqual(self.answer(self.client(TEACHER), self.mine, "no").get_json()["status"], "rejected")
        row = capture_store.get_capture(self.mine)
        self.assertEqual((row["status"], row["has_photo"]), ("rejected", 0))
        self.assertIsNone(capture_store.get_photo(self.mine))
        self.assertEqual(self.client(TEACHER).get(f"/captures/{self.mine}/photo").status_code, 404)
        # Part 2: a "No" also raises that emotion's threshold, which is logged as "calibrate"
        self.assertEqual([r["action"] for r in capture_store.audit_log(self.mine)], ["reject", "calibrate"])

    def test_delete_now_and_feedback_given(self):
        head = self.client(HEAD)
        self.answer(head, self.theirs, "yes")
        answer = head.post(f"/api/captures/{self.theirs}/feedback", headers=FETCH, json={"given": True})
        self.assertTrue(answer.get_json()["given"])
        self.assertEqual(capture_store.get_capture(self.theirs)["feedback_given"], 1)
        self.assertIn(f'data-id="{self.theirs}"', head.get("/review").data.decode())   # Accepted cases merged (11-24)
        teacher = self.client(TEACHER)
        self.assertEqual(teacher.post(f"/api/captures/{self.mine}/delete", headers=FETCH).get_json()["status"],
                         "deleted_on_request")
        self.assertIsNone(capture_store.get_photo(self.mine))
        self.assertEqual(teacher.post(f"/api/captures/{self.mine}/delete", headers=FETCH).status_code, 409)
        self.assertEqual(self.client(TEACHER).post(f"/api/captures/{self.mine}/feedback", headers=FETCH,
                                                   json={"given": True}).status_code, 403)

    def test_bad_answer(self):
        self.assertEqual(self.answer(self.client(TEACHER), self.mine, "maybe").status_code, 400)


class TestDashboardParts(ReviewTestCase):
    def test_sidebar_badge_and_links(self):
        teacher = self.client(TEACHER, unlock=False).get("/live").data.decode()
        self.assertIn('id="capture-badge"', teacher)
        self.assertIn('>1</span></a>', teacher)                         # own pending captures only
        self.assertNotIn('href="/accepted"', teacher)
        head = self.client(HEAD, unlock=False).get("/live").data.decode()
        self.assertNotIn('href="/accepted"', head)                     # 2026-11-24: part of Review captures now
        self.assertIn('>2</span></a>', head)
        self.assertNotIn('id="capture-chip"', head)                    # demo: never a capture chip
        app.config["ENGINE"].is_demo = False                             # like a real camera lesson
        self.assertIn('id="capture-chip" href="/review"', self.client(HEAD, unlock=False).get("/live").data.decode())

    def test_precision_on_evaluation_page(self):
        head = self.client(HEAD)
        head.post(f"/api/captures/{self.mine}/review", headers=FETCH, json={"answer": "yes"})
        head.post(f"/api/captures/{self.theirs}/review", headers=FETCH, json={"answer": "no"})
        stats = capture_store.review_stats()
        self.assertEqual(stats["overall"], {"captured": 2, "reviewed": 2, "accepted": 1, "rejected": 1,
                                            "not_reviewed": 0, "precision": 50, "false_rate": 50})
        self.assertEqual(stats["per_emotion"]["sad"]["precision"], 100)
        self.assertEqual(stats["per_emotion"]["fear"]["precision"], 0)
        self.assertIsNone(stats["per_emotion"]["angry"]["precision"])
        page = head.get("/evaluation").data.decode()
        self.assertIn('id="capture-precision"', page)
        self.assertIn("Overall: 50% of the reviewed captures were correct", page)
        self.assertNotIn("<img", page.split('id="capture-precision"')[1].split("</section>")[0])


if __name__ == "__main__":
    unittest.main()
