# Job 1 (2026-11-23): the capture feature checked END TO END, step by step, with a DRAWN test face (a fixture made in
# memory with OpenCV - never a dataset image, never a student):
#   capture -> encrypted photo + database row -> "Review captures" -> the lecturer sees the photo -> Yes
#   -> "Accepted cases" (head of department: counts only) -> 7-day deletion (faked date) -> audit log
# Run from the project folder:  python -m unittest tests.test_capture_job1 -v

import os
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import cv2
import numpy as np

import config
from app import app
from core.capture import crop_face, seat_position
from core.demo import DemoEngine
from tests.test_capture_database import FETCH, HEAD, TEACHER, DatabaseTestCase
from web import capture_service, capture_store
from database import db
from web.security import login_limiter

OTHER = {"email": "other.lecturer@uni.edu", "password": "other-pass-1", "role": "Teacher"}


def drawn_classroom():
    """A 1280 x 720 'camera picture' with ONE drawn cartoon face, front row, left (made in memory)."""
    frame = np.full((720, 1280, 3), 90, np.uint8)
    centre = (230, 560)
    cv2.circle(frame, centre, 80, (150, 180, 210), -1)                     # head
    for dx in (-30, 30):
        cv2.circle(frame, (centre[0] + dx, centre[1] - 20), 10, (40, 40, 40), -1)   # eyes
    cv2.ellipse(frame, (centre[0], centre[1] + 35), (30, 12), 0, 180, 360, (40, 40, 90), 4)   # sad mouth
    cv2.putText(frame, "TEST", (170, 680), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (255, 255, 255), 2)
    return frame, (150, 480, 160, 160)


class TestSeatPosition(unittest.TestCase):
    def test_rows_and_sides(self):
        self.assertEqual(seat_position((150, 480, 160, 160), 1280, 720), "front-left")
        self.assertEqual(seat_position((600, 300, 80, 80), 1280, 720), "middle-centre")
        self.assertEqual(seat_position((1100, 20, 60, 60), 1280, 720), "back-right")


class TestWholeCaptureChain(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(config, "CAPTURE_CRITICAL", True)
        patch.start()
        self.addCleanup(patch.stop)
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        login_limiter.failures.clear()
        capture_store.record_consent(self.lesson, self.teacher["id"], True, capture_chosen=True, class_id=1,
                                     class_allowed=True)
        other_id = db.create_user("Other Lecturer", OTHER["email"], OTHER["password"], "Teacher")
        db.create_class(other_id, "IT300", "Databases")

    def client(self, account):
        client = app.test_client()
        client.post("/login", data=account)
        client.post("/review", data={"password": account["password"]})       # password again (capture pages)
        return client

    def test_every_step(self):
        files_before = set(os.listdir(config.BASE_DIR))
        # 1. capture: the camera module crops ONE face and works out its position (no name, no identity)
        frame, box = drawn_classroom()
        crop = crop_face(frame, box, 224, 60)
        capture = {"anon_id": "S03", "emotion": "sad", "confidence": 0.82, "crop": crop,
                   "probabilities": [0.05, 0.02, 0.03, 0.02, 0.06, 0.82, 0.0],
                   "position": seat_position(box, frame.shape[1], frame.shape[0])}
        with mock.patch.object(capture_store, "capture_allowed", return_value=True):
            capture_id = capture_service.save_capture(self.lesson, self.teacher["id"], 1, capture)
        self.assertIsNotNone(capture_id, "step 1: capture not saved")

        # 2. encrypted photo + database row with the numbers
        stored = self.raw("SELECT * FROM critical_captures WHERE id = ?", (capture_id,))[0]
        self.assertNotEqual(stored["image_enc"][:2], b"\xff\xd8")                 # not a plain JPEG
        self.assertEqual((stored["status"], stored["emotion"], stored["position"]), ("pending", "sad", "front-left"))
        photo = cv2.imdecode(np.frombuffer(capture_store.get_photo(capture_id), np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(photo.shape, (224, 224, 3))                               # one face crop, not the frame
        delete_after = datetime.strptime(stored["delete_after"], "%Y-%m-%dT%H:%M:%SZ")
        captured = datetime.strptime(stored["captured_at"], "%Y-%m-%dT%H:%M:%SZ")
        self.assertEqual((delete_after - captured).days, config.RETENTION_DAYS)

        # 3. "Review captures": emotion, confidence, date + time, class, lesson, position, countdown
        lecturer = self.client(TEACHER)
        page = lecturer.get("/review").data.decode()
        self.assertIn(f'data-id="{capture_id}"', page)
        self.assertIn("Confidence 82%", page)
        self.assertIn("DEMO101", page)                                              # class
        self.assertIn("Position: front row, left", page)
        self.assertIn(f"Deleted in {config.RETENTION_DAYS} days", page)
        self.assertIn(datetime.now().strftime("%d %b %Y"), page)                    # date (+ time)

        # 4. the lecturer of that class sees the photo (decrypted in memory, logged); others never
        sharp = lecturer.get(f"/captures/{capture_id}/photo?show=1")
        self.assertEqual((sharp.status_code, sharp.mimetype), (200, "image/jpeg"))
        self.assertIn("no-store", sharp.headers["Cache-Control"])
        self.assertEqual(self.client(OTHER).get(f"/captures/{capture_id}/photo?show=1").status_code, 403)
        head = self.client(HEAD)
        self.assertEqual(head.get(f"/captures/{capture_id}/photo?show=1").status_code, 403)

        # 5. Yes -> accepted (the photo is kept until the 7 days are over)
        answer = lecturer.post(f"/api/captures/{capture_id}/review", headers=FETCH, json={"answer": "yes"}).get_json()
        self.assertEqual(answer["status"], "accepted")
        self.assertIsNotNone(capture_store.get_photo(capture_id))

        # 6. Accepted cases (rule of 2026-11-23): now the head of department may see the accepted photo (logged)
        # (2026-11-24: Accepted cases is part of the head's Review page - status table with photo + Feedback given)
        accepted = head.get("/review").data.decode()
        self.assertIn(f'data-id="{capture_id}"', accepted)
        self.assertIn('class="toggle feedback-given"', accepted)
        self.assertIn(f"/captures/{capture_id}/photo", accepted)
        self.assertEqual(head.get(f"/captures/{capture_id}/photo?show=1").status_code, 200)
        review = head.get("/review").data.decode()
        self.assertIn('id="class-counts"', review)
        self.assertIn('id="capture-status"', review)
        self.assertIn(f"/captures/{capture_id}/photo", review)          # 2026-11-24: the same photo as the lecturer

        # 7. 7-day deletion with a faked date: photo gone from the database file, the numbers stay
        self.assertEqual(capture_store.cleanup(datetime.now(timezone.utc) + timedelta(days=6))["auto_deleted"], 0)
        result = capture_store.cleanup(datetime.now(timezone.utc) + timedelta(days=config.RETENTION_DAYS, hours=1))
        self.assertEqual((result["auto_deleted"], result["vacuumed"]), (1, True))
        row = capture_store.get_capture(capture_id)
        self.assertEqual((row["status"], row["has_photo"], row["emotion"]), ("accepted", 0, "sad"))
        self.assertIsNone(capture_store.get_photo(capture_id))
        with open(config.DATABASE_PATH, "rb") as f:                                # no photo bytes left in the file
            self.assertNotIn(stored["image_enc"][:40], f.read())
        self.assertEqual(capture_store.review_stats()["overall"]["accepted"], 1)    # still counted

        # 8. audit log: view, Yes and the deletion - and the chain is unchanged
        actions = [r["action"] for r in capture_store.audit_log(capture_id)]
        self.assertEqual(actions, ["view", "accept", "view", "auto_delete"])     # 2nd view = head of department
        self.assertTrue(capture_store.verify_audit_log()["ok"])
        self.assertEqual(set(os.listdir(config.BASE_DIR)), files_before)          # no image file anywhere

    def test_pending_photo_expires_and_cleanup_runs_at_start_and_daily(self):
        with mock.patch.object(capture_store, "capture_allowed", return_value=True):
            frame, box = drawn_classroom()
            capture_id = capture_service.save_capture(self.lesson, self.teacher["id"], 1, {
                "anon_id": "S07", "emotion": "fear", "confidence": 0.9, "crop": crop_face(frame, box, 224, 60)})
        later = datetime.now(timezone.utc) + timedelta(days=8)
        with mock.patch.object(capture_store, "utc_text",
                               lambda moment=None: (moment or later).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")):
            self.assertEqual(capture_service.run_cleanup()["expired"], 1)            # the same call as at start-up
        self.assertEqual(capture_store.get_capture(capture_id)["status"], "expired")
        self.assertEqual([r["action"] for r in capture_store.audit_log(capture_id)], ["expire"])
        # the daily thread calls run_cleanup again and again
        import threading
        stop, calls = threading.Event(), []
        with mock.patch.object(capture_service, "run_cleanup", lambda: calls.append(1)):
            capture_service.start_daily_cleanup(every_seconds=0.05, stop=stop)
            time.sleep(0.3)
            stop.set()
        self.assertGreaterEqual(len(calls), 2)
        with open(os.path.join(config.BASE_DIR, "app.py"), encoding="utf-8") as f:
            source = f.read()
        self.assertIn("run_cleanup()", source)                                      # at every start
        self.assertIn("start_daily_cleanup(", source)                               # once a day


if __name__ == "__main__":
    unittest.main()
