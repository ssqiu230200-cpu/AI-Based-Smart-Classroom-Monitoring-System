# Tests for Step 5 of "Critical emotion capture": what Yes / No mean, and the automatic deletion.
#  - No  -> rejected, photo deleted at once, the linked class alert = "rejected by lecturer", not counted
#  - Yes -> accepted, counted, photo kept until delete_after, then deleted automatically (still counted)
#  - not reviewed -> never counted, photo deleted at delete_after, status "expired"
#  - the clean-up runs at every start and once a day, is logged (proof, no image) and rebuilds the file
#  - the rows with the numbers always stay
# Run from the project folder:  python -m unittest tests.test_capture_cleanup -v

import os
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import config
from app import app
from core.demo import DemoEngine
from tests.test_capture_database import FETCH, PHOTO, TEACHER, DatabaseTestCase
from web import capture_service, capture_store
from web.security import login_limiter

NOW = datetime.now(timezone.utc)
OLD = NOW - timedelta(days=8)                       # captured 8 days ago: its 7 days are over


class TestCleanup(DatabaseTestCase):
    def old_capture(self, anon_id="S01", **extra):
        return capture_store.add_capture(self.lesson, 1, self.teacher["id"], anon_id, "sad", 0.8, 2, PHOTO, 7,
                                         captured_at=OLD, **extra)

    def test_not_reviewed_expires(self):
        capture_id = self.old_capture()
        self.assertEqual(capture_store.cleanup(), {"expired": 1, "auto_deleted": 0, "vacuumed": True})
        row = capture_store.get_capture(capture_id)
        self.assertEqual((row["status"], row["has_photo"]), ("expired", 0))
        self.assertEqual([r["action"] for r in capture_store.audit_log(capture_id)], ["expire"])
        stats = capture_store.review_stats()["overall"]
        self.assertEqual((stats["accepted"], stats["not_reviewed"]), (0, 1))      # never counted

    def test_accepted_photo_deleted_after_7_days_but_still_counted(self):
        capture_id = self.old_capture()
        capture_store.set_review(capture_id, "accepted", self.teacher["id"])
        self.assertEqual(capture_store.cleanup()["auto_deleted"], 1)
        row = capture_store.get_capture(capture_id)
        self.assertEqual((row["status"], row["has_photo"]), ("accepted", 0))
        self.assertEqual(capture_store.review_stats()["overall"]["accepted"], 1)
        self.assertEqual([r["action"] for r in capture_store.audit_log(capture_id)], ["auto_delete"])

    def test_recent_photos_are_kept(self):
        recent = self.capture()
        capture_store.set_review(self.capture(anon_id="S02"), "accepted", self.teacher["id"])
        self.assertEqual(capture_store.cleanup(), {"expired": 0, "auto_deleted": 0, "vacuumed": False})
        self.assertIsNotNone(capture_store.get_photo(recent))
        self.assertEqual(len(capture_store.list_captures()), 2)

    def test_photo_bytes_gone_from_the_file_and_rows_stay(self):
        capture_id = self.old_capture()
        stored = self.raw("SELECT image_enc FROM critical_captures WHERE id = ?", (capture_id,))[0]["image_enc"]
        capture_store.cleanup()
        with open(config.DATABASE_PATH, "rb") as f:
            self.assertNotIn(stored[50:110], f.read())
        self.assertEqual(len(capture_store.list_captures()), 1)

    def test_every_run_is_logged_without_images(self):
        self.old_capture()
        capture_store.cleanup()
        capture_store.cleanup()                                   # second run: nothing left to delete
        rows = self.raw("SELECT expired, auto_deleted, vacuumed FROM capture_cleanup_log ORDER BY id")
        self.assertEqual([tuple(r) for r in rows], [(1, 0, 1), (0, 0, 0)])
        columns = {r["name"] for r in self.raw("PRAGMA table_info(capture_cleanup_log)")}
        self.assertEqual(columns, {"id", "ran_at", "expired", "auto_deleted", "vacuumed"})
        self.assertTrue(capture_store.verify_audit_log()["ok"])

    def test_runs_even_when_the_feature_is_off(self):
        self.old_capture()
        with mock.patch.object(config, "CAPTURE_CRITICAL", False):
            self.assertEqual(capture_service.run_cleanup()["expired"], 1)

    def test_runs_at_every_start_and_once_a_day(self):
        with open(os.path.join(config.BASE_DIR, "app.py"), encoding="utf-8") as f:
            source = f.read()
        main = source[source.index("def main("):]
        self.assertLess(main.index("capture_service.run_cleanup()"), main.index("db.prepare_demo_database()"))
        self.assertIn("capture_service.start_daily_cleanup()", main)
        runs = []
        with mock.patch.object(capture_service, "run_cleanup", lambda: runs.append(1)):
            stop = threading.Event()
            thread = capture_service.start_daily_cleanup(every_seconds=0.05, stop=stop)
            time.sleep(0.5)
            stop.set()                                            # the test thread ends (no leftover thread)
            thread.join(2)
        self.assertGreaterEqual(len(runs), 2)
        self.assertFalse(thread.is_alive())


class TestYesNoAndTheAlert(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(config, "CAPTURE_CRITICAL", True)       # also for setUp (the password page)
        patch.start()
        self.addCleanup(patch.stop)
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        login_limiter.failures.clear()
        self.client = app.test_client()
        self.client.post("/login", data=TEACHER)
        self.client.post("/review", data={"password": TEACHER["password"]})

    def answer(self, capture_id, value):
        return self.client.post(f"/api/captures/{capture_id}/review", headers=FETCH, json={"answer": value}).get_json()

    def test_no_rejects_the_linked_alert(self):
        capture_id = self.capture(alert_number=1)
        answer = self.answer(capture_id, "no")
        self.assertEqual((answer["status"], answer["alert"]), ("rejected", "rejected"))
        self.assertEqual(answer["message"], "Saved. The alert was marked: rejected by lecturer.")
        self.assertEqual(capture_store.alert_reviews(self.lesson), {1: "rejected"})
        self.assertIsNone(capture_store.get_photo(capture_id))
        self.assertEqual(capture_store.review_stats()["overall"]["accepted"], 0)

    def test_one_yes_confirms_the_alert(self):
        self.answer(self.capture(anon_id="S01", alert_number=2), "no")
        self.assertEqual(self.answer(self.capture(anon_id="S02", alert_number=2), "yes")["alert"], "confirmed")
        self.answer(self.capture(anon_id="S03", alert_number=2), "no")
        self.assertEqual(capture_store.alert_reviews(self.lesson), {2: "confirmed"})

    def test_captures_without_an_alert_and_unanswered_ones(self):
        self.assertIsNone(self.answer(self.capture(anon_id="S01"), "no")["alert"])
        self.capture(anon_id="S02", alert_number=3)                   # not answered yet
        self.assertEqual(capture_store.alert_reviews(self.lesson), {})

    def test_the_alert_number_is_saved_with_the_capture(self):
        capture_store.record_consent(self.lesson, self.teacher["id"], True, capture_chosen=True, class_id=1,
                                     class_allowed=True)
        from core.capture import crop_face
        from tests.test_capture_flow import BOX, FRAME
        capture_service.save_capture(self.lesson, self.teacher["id"], 1, {
            "anon_id": "S09", "emotion": "angry", "confidence": 0.8, "crop": crop_face(FRAME, BOX, 224, 60),
            "alert_number": 4})
        self.assertEqual(capture_store.list_captures(lesson_id=self.lesson)[0]["alert_number"], 4)


if __name__ == "__main__":
    unittest.main()
