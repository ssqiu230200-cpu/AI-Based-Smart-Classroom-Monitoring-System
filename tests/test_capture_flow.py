# Tests for Step 3 of "Critical emotion capture": WHEN a face crop is taken and how it is saved.
#  - each student separately: their OWN critical emotion for 10 s with confidence >= 0.60
#  - normal emotions never; a class-wide low moment captures nobody; never twice per student + emotion
#  - safety limit; not in Quiz / Exam or Video; not when the face is too small or not visible
#  - only the face crop (a small copy, never the full frame), saved encrypted as "pending"
#  - no capture without the "Students were informed" tick; never in demo mode; no files written
#  - Live Monitor: small "N to review" chip; student notice: one extra sentence (only when on)
# Run from the project folder:  python -m unittest tests.test_capture_flow -v

import os
import time
import unittest
from unittest import mock

import numpy as np

import config
from app import app
from core import capture_rules
from core.capture import CaptureWatcher, crop_face
from core.demo import DemoEngine
from core.engine import BaseEngine
from tests.test_capture_database import FETCH, HEAD, TEACHER, DatabaseTestCase
from web import capture_service, capture_store
from web.history import SessionSaver
from web.security import login_limiter

SETTINGS = dict(capture_rules.DEFAULT_CAPTURE_SETTINGS)
FRAME = np.random.default_rng(0).integers(0, 255, (720, 1280, 3), dtype=np.uint8)
BOX = (500, 200, 120, 140)                        # a face of 120 x 140 pixels


def student(anon_id, emotion, confidence=80, box=BOX):
    return {"id": anon_id, "emotion": emotion, "confidence": confidence, "box": box}


def watcher(settings=None, priority=None):
    w = CaptureWatcher()
    w.reset({"settings": {**SETTINGS, **(settings or {})}, "priority": priority or capture_rules.priority()})
    return w


def run(w, seconds, make_students, activity="lecture", step=0.5, start=1000.0):
    """Feeds the watcher for `seconds` (one analysed frame every `step` s). Returns all captures."""
    captures, now = [], start
    while now <= start + seconds:
        students = make_students(now - start)
        captures += w.update(now, students, {s["id"] for s in students}, FRAME, activity)
        now += step
    return captures


class TestWhenToCapture(unittest.TestCase):
    def test_after_10_seconds_once(self):
        self.assertEqual(run(watcher(), 9.5, lambda t: [student("S01", "sad")]), [])
        captures = run(watcher(), 60, lambda t: [student("S01", "sad")])
        self.assertEqual([(c["anon_id"], c["emotion"]) for c in captures], [("S01", "sad")])     # once only
        self.assertAlmostEqual(captures[0]["confidence"], 0.8)

    def test_normal_emotions_never(self):
        for emotion in ("happy", "surprise", "neutral"):
            self.assertEqual(run(watcher(), 60, lambda t: [student("S01", emotion, 99)]), [], emotion)

    def test_another_critical_emotion_is_captured_once_more(self):
        captures = run(watcher(), 60, lambda t: [student("S01", "sad" if t < 25 else "angry")])
        self.assertEqual([c["emotion"] for c in captures], ["sad", "angry"])

    def test_low_confidence_or_a_break_starts_again(self):
        self.assertEqual(run(watcher(), 60, lambda t: [student("S01", "sad", 55)]), [])   # not ABOVE 0.55
        # sad 8 s, neutral for a moment, sad 8 s: never 10 s without a break
        self.assertEqual(run(watcher(), 17, lambda t: [student("S01", "neutral" if 8 <= t < 9 else "sad")]), [])

    def test_class_wide_low_moment_captures_nobody(self):
        # 24 students, ALL low the whole minute (100% low share), but nobody keeps one emotion for 10 s
        def whole_class(t):
            return [student(f"S{i:02d}", ("sad", "angry", "fear")[(int(t // 4) + i) % 3]) for i in range(1, 25)]
        self.assertEqual(run(watcher(), 60, whole_class), [])

    def test_each_student_separately_and_the_safety_limit(self):
        five = lambda t: [student(f"S0{i}", "fear") for i in range(1, 6)]   # noqa: E731
        self.assertEqual(len(run(watcher(), 15, five)), 5)
        self.assertEqual(len(run(watcher({"max_per_lesson": 2}), 15, five)), 2)

    def test_all_four_activities_capture(self):
        # 2026-11-24 (student): Lecture, Group work, Quiz / Exam and Video all capture (before: not Quiz / Video)
        for activity in config.ACTIVITIES:
            self.assertEqual(len(run(watcher(), 15, lambda t: [student("S01", "sad")], activity=activity)), 1, activity)

    def test_small_or_hidden_faces_are_not_captured(self):
        self.assertEqual(run(watcher(), 30, lambda t: [student("S01", "sad", box=(10, 10, 40, 40))]), [])
        w = watcher()
        captures = []
        for second in range(30):                              # the student is tracked but not visible now
            captures += w.update(1000 + second, [student("S01", "sad")], set(), FRAME, "lecture")
        self.assertEqual(captures, [])

    def test_once_per_emotion_off(self):
        captures = run(watcher({"once_per_emotion": False}), 31, lambda t: [student("S01", "sad")])
        self.assertEqual(len(captures), 3)                      # every 10 s (the safety limit still applies)

    def test_emotion_switched_to_normal_by_the_head_of_department(self):
        priority = {**capture_rules.priority(), "sad": "normal"}
        self.assertEqual(run(watcher(priority=priority), 60, lambda t: [student("S01", "sad")]), [])

    def test_no_plan_no_capture(self):
        w = CaptureWatcher()
        self.assertEqual(run(w, 60, lambda t: [student("S01", "sad")]), [])


class TestCrop(unittest.TestCase):
    def test_only_a_small_square_copy_of_the_face(self):
        crop = crop_face(FRAME, BOX, 224, 60)
        self.assertEqual(crop.shape, (224, 224, 3))
        self.assertFalse(np.shares_memory(crop, FRAME))           # a copy, the frame itself is never kept

    def test_face_at_the_edge_stays_inside_the_frame(self):
        self.assertEqual(crop_face(FRAME, (1200, 650, 80, 70), 224, 60).shape, (224, 224, 3))

    def test_too_small(self):
        self.assertIsNone(crop_face(FRAME, (0, 0, 59, 80), 224, 60))


class FakeCameraEngine(BaseEngine):
    """A real (not demo) engine without a camera: only to check how start_session prepares the capture."""

    def _run(self):
        while self.running:
            time.sleep(0.05)


@mock.patch.object(config, "CAPTURE_CRITICAL", True)
class TestSaving(DatabaseTestCase):
    def saver(self, informed, chosen=True):
        """A lesson start. chosen = the lecturer ticked "Capture critical emotions in this lesson"."""
        saver = SessionSaver()
        saver("session_started", {"started_at": time.time(), "class_name": "x", "demo": False,
                                  "teacher_id": self.teacher["id"], "class_id": 1, "students_informed": informed,
                                  "capture_chosen": chosen, "class_allowed": informed})   # class 1: allowed by the head
        return saver

    def send(self, saver):
        crop = crop_face(FRAME, BOX, 224, 60)
        saver("critical_capture", {"anon_id": "S03", "emotion": "sad", "confidence": 0.72, "crop": crop})
        capture_service.WORKER.wait()                 # saved by the background worker

    def test_saved_encrypted_as_pending(self):
        files_before = set(os.listdir(config.BASE_DIR))
        saver = self.saver(True)
        self.send(saver)
        rows = capture_store.list_captures(lesson_id=saver.session_id)
        self.assertEqual([(r["anon_id"], r["emotion"], r["status"], r["severity"]) for r in rows],
                         [("S03", "sad", "pending", 2)])
        photo = capture_store.get_photo(rows[0]["id"])
        self.assertEqual(photo[:2], b"\xff\xd8")                  # a JPEG, made in memory
        self.assertLess(len(photo), 40_000)
        self.assertEqual(set(os.listdir(config.BASE_DIR)), files_before)     # no image file anywhere

    def test_no_capture_without_the_tick(self):
        saver = self.saver(False)
        self.send(saver)
        self.assertEqual(capture_store.list_captures(lesson_id=saver.session_id), [])

    def test_no_capture_when_the_lecturer_did_not_tick_the_lesson_box(self):
        saver = self.saver(True, chosen=False)
        self.send(saver)
        self.assertEqual(capture_store.list_captures(lesson_id=saver.session_id), [])

    def test_plan(self):
        self.assertIsNotNone(capture_service.plan_for_lesson(True, is_demo=False, lecturer_chose=True))
        self.assertIsNone(capture_service.plan_for_lesson(True, is_demo=False))                       # box unticked
        self.assertIsNone(capture_service.plan_for_lesson(False, is_demo=False, lecturer_chose=True))  # not informed
        self.assertIsNone(capture_service.plan_for_lesson(True, is_demo=True, lecturer_chose=True))    # demo: never
        with mock.patch.object(config, "CAPTURE_CRITICAL", False):                                     # admin switch off
            self.assertIsNone(capture_service.plan_for_lesson(True, is_demo=False, lecturer_chose=True))

    def test_engine_uses_the_plan_but_the_demo_never(self):
        engine = FakeCameraEngine()
        engine.capture_plan = capture_service.plan_for_lesson(True, False, True)
        engine.start_session()
        self.assertTrue(engine.capture_watcher.active)
        engine.stop_session()
        demo = DemoEngine(seed=0)
        demo.capture_plan = capture_service.plan_for_lesson(True, False, True)
        demo.start_session()
        self.assertFalse(demo.capture_watcher.active)
        demo.stop_session()


class TestDashboard(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        app.config["TESTING"] = True
        login_limiter.failures.clear()
        self.engine = DemoEngine(seed=0)
        self.engine.is_demo = False                   # behave like a real camera lesson for the numbers
        app.config["ENGINE"] = self.engine
        self.saved_saver = app.config.get("SAVER")
        app.config["SAVER"] = saver = SessionSaver()
        saver.session_id = self.lesson
        self.addCleanup(lambda: app.config.__setitem__("SAVER", self.saved_saver))

    def client(self, account):
        client = app.test_client()
        client.post("/login", data=account)
        return client

    def test_feature_off_nothing_new(self):
        teacher = self.client(TEACHER)
        self.assertNotIn("capture", teacher.get("/api/live").get_json())
        self.assertNotIn('id="capture-chip"', teacher.get("/live").data.decode())
        self.assertNotIn("Photos of critical moments", teacher.get("/evaluation/notice").data.decode().split("window.I18N")[0])

    @mock.patch.object(config, "CAPTURE_CRITICAL", True)
    def test_to_review_number_and_notice(self):
        self.capture()
        self.capture(emotion="angry", anon_id="S07")
        teacher = self.client(TEACHER)
        self.assertEqual(teacher.get("/api/live").get_json()["capture"]["to_review"], 2)
        self.assertIn('id="capture-chip"', teacher.get("/live").data.decode())
        self.assertIn("Photos of critical moments are kept for lecturer review for up to 7 days, then deleted.",
                      teacher.get("/evaluation/notice").data.decode())
        self.assertEqual(self.client(HEAD).get("/api/live").get_json()["capture"]["to_review"], 2)
        self.assertNotIn("image", str(teacher.get("/api/live").get_json()["capture"]))       # numbers only


if __name__ == "__main__":
    unittest.main()
