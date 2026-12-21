# Tests for Part 2 (2026-11-22): capture AT THE MOMENT of a critical emotion ("reads" rule).
# Simulated sequences of CNN reads on a picture made in memory (no camera, no real face, nothing saved).
# Run from the project folder:  python -m unittest tests.test_capture_moment -v

import glob
import os
import tempfile
import unittest
from unittest import mock

import numpy as np

import config
from core import capture_rules
from core.capture import CaptureWatcher
from core.engagement import EMOTIONS
from web import capture_crypto, capture_service, capture_store
from database import db

BOX = (400, 200, 160, 160)                       # a big, near face
rng = np.random.default_rng(0)
SHARP = rng.integers(70, 190, (720, 1280, 3), dtype=np.uint8)     # bright, sharp texture (not a real face)
DARK = (SHARP // 8).astype(np.uint8)


def probs(emotion, confidence):
    """7 probabilities with `confidence` for one emotion (the rest shared equally)."""
    p = np.full(len(EMOTIONS), (1 - confidence) / (len(EMOTIONS) - 1))
    p[EMOTIONS.index(emotion)] = confidence
    return p


def plan(**limits):
    settings = dict(capture_rules.DEFAULT_CAPTURE_SETTINGS)
    return {"settings": settings, "priority": capture_rules.priority(), "limits": limits}


def run(watcher, sequence, frame=SHARP, yaw=None, start=1000.0, step=0.5):
    """sequence: list of (emotion, confidence), one CNN read every `step` seconds. Returns all captures."""
    captures = []
    for i, (emotion, confidence) in enumerate(sequence):
        now = start + i * step
        student = {"id": "S01", "box": BOX, "emotion": emotion, "confidence": 100 * confidence}
        reads = {"S01": {"time": now, "probs": probs(emotion, confidence), "yaw": yaw}}
        captures += watcher.update(now, [student], {"S01"}, frame, "lecture", None, reads)
    return captures


class TestReadsRule(unittest.TestCase):
    def setUp(self):
        self.patch = mock.patch.object(config, "CAPTURE_RULE", "reads")
        self.patch.start()
        self.w = CaptureWatcher()
        self.w.reset(plan())

    def tearDown(self):
        self.patch.stop()

    def test_one_and_a_half_seconds_sad_gives_exactly_one_capture(self):
        sequence = [("neutral", 0.8)] * 2 + [("sad", 0.8)] * 4 + [("neutral", 0.8)] * 4    # sad for 1.5 s
        captures = run(self.w, sequence)
        self.assertEqual(len(captures), 1)
        self.assertEqual(captures[0]["emotion"], "sad")
        self.assertEqual(captures[0]["crop"].shape, (224, 224, 3))               # one small face crop only
        self.assertEqual(len(captures[0]["probabilities"]), 7)

    def test_one_frame_sad_never(self):
        self.assertEqual(run(self.w, [("neutral", 0.8)] * 3 + [("sad", 0.9)] + [("neutral", 0.8)] * 6), [])
        self.assertEqual(self.w.status()["why_not"]["reason"], "waiting")

    def test_two_of_three_with_one_flip(self):
        # the old rule failed exactly here: sad, neutral for a moment, sad -> now 1 capture
        self.assertEqual(len(run(self.w, [("sad", 0.8), ("neutral", 0.6), ("sad", 0.8)])), 1)

    def test_highest_confidence_crop_is_saved(self):
        captures = run(self.w, [("sad", 0.75), ("sad", 0.92)])
        self.assertAlmostEqual(captures[0]["confidence"], 0.92)

    def test_cooldown_30_seconds_for_the_same_face(self):
        # 2026-11-24 (student): the interval was halved, 60 s -> 30 s
        self.assertEqual(config.CAPTURE_FACE_COOLDOWN_SECONDS, 30)
        sad_10s = [("sad", 0.8)] * 20                                           # 10 s of sad
        self.assertEqual(len(run(self.w, sad_10s, start=1000)), 1)               # not 10 captures
        self.assertEqual(self.w.status()["why_not"]["reason"], "cooldown")
        self.assertEqual(len(run(self.w, sad_10s[:10], start=1015)), 0)          # 15 s later: still cooling down
        self.assertEqual(len(run(self.w, sad_10s, start=1031)), 1)               # after 30 s: again

    def test_threshold_is_above_0_55(self):
        self.assertEqual(config.CAPTURE_MIN_CONFIDENCE, 0.55)
        self.assertEqual(run(self.w, [("sad", 0.55)] * 4), [])                   # exactly 0.55: not above
        self.assertEqual(len(run(self.w, [("sad", 0.56)] * 4, start=2000)), 1)   # 0.56: captured

    def test_all_four_activities(self):
        for i, activity in enumerate(config.ACTIVITIES):
            w = CaptureWatcher()
            w.reset(plan())
            captures = []
            for k in range(3):
                now = 1000.0 + k * 0.5
                student = {"id": "S01", "box": BOX, "emotion": "sad", "confidence": 80}
                captures += w.update(now, [student], {"S01"}, SHARP, activity, None,
                                     {"S01": {"time": now, "probs": probs("sad", 0.8), "yaw": None}})
            self.assertEqual(len(captures), 1, activity)

    def test_error_is_kept_and_shown(self):
        self.w.fail("capture check failed: test")
        self.assertEqual(self.w.status()["error"], "capture check failed: test")
        self.w.reset(plan())
        self.assertIsNone(self.w.status()["error"])

    def test_lesson_limit_30(self):
        self.assertEqual(config.CAPTURE_MAX_PER_LESSON, 30)
        self.w.count = 30
        self.assertEqual(run(self.w, [("sad", 0.8)] * 3), [])
        self.assertEqual(self.w.status()["why_not"]["reason"], "limit")

    def test_normal_emotions_never(self):
        for emotion in ("happy", "neutral", "surprise"):
            self.assertEqual(run(self.w, [(emotion, 0.97)] * 6), [], emotion)

    def test_low_confidence_reason_with_value(self):
        self.assertEqual(run(self.w, [("sad", 0.52)] * 4), [])
        why = self.w.status()["why_not"]
        self.assertEqual((why["reason"], why["value"]), ("low_confidence", 0.52))

    def test_dark_turned_and_small_faces_skipped(self):
        self.assertEqual(run(self.w, [("sad", 0.8)] * 4, frame=DARK), [])
        self.assertEqual(self.w.status()["why_not"]["reason"], "dark")
        self.w.reset(plan())
        self.assertEqual(run(self.w, [("sad", 0.8)] * 4, yaw=60), [])            # turned more than 45 degrees
        self.assertEqual(self.w.status()["why_not"]["reason"], "turned")
        self.w.reset(plan())
        small = (400, 200, 40, 40)
        student = {"id": "S01", "box": small, "emotion": "sad", "confidence": 80}
        for i in range(4):
            self.w.update(1000 + i * 0.5, [student], {"S01"}, SHARP, "lecture", None,
                          {"S01": {"time": 1000 + i * 0.5, "probs": probs("sad", 0.8), "yaw": None}})
        self.assertEqual(self.w.status()["why_not"]["reason"], "small")

    def test_emotion_threshold_is_used(self):
        self.w.reset(plan(sad=0.85))                                            # sad was raised after "No"s
        self.assertEqual(run(self.w, [("sad", 0.8)] * 4), [])
        self.assertEqual(len(run(self.w, [("angry", 0.8)] * 4, start=2000)), 1)  # angry still at 0.55

    def test_no_plan_no_capture(self):
        w = CaptureWatcher()                                                     # a gate is OFF -> no plan
        self.assertEqual(run(w, [("sad", 0.9)] * 6), [])

    def test_crops_only_in_memory_and_dropped(self):
        run(self.w, [("sad", 0.8)] * 2)
        self.assertEqual(self.w.buffer, {})                                      # handed over: buffer empty


class TestGates(unittest.TestCase):
    def test_which_gate_is_off(self):
        self.assertEqual(capture_service.gate_off(False, True, True), "department")
        self.assertEqual(capture_service.gate_off(True, False, True), "class")
        self.assertEqual(capture_service.gate_off(True, True, False), "lesson")
        self.assertEqual(capture_service.gate_off(True, True, True, is_demo=True), "demo")
        self.assertIsNone(capture_service.gate_off(True, True, True))

    def test_gate_off_gives_no_plan(self):
        with mock.patch.object(config, "CAPTURE_CRITICAL", True):
            self.assertIsNone(capture_service.plan_for_lesson(False, False, True))   # class not allowed
            self.assertIsNone(capture_service.plan_for_lesson(True, False, False))   # not chosen for the lesson


class TestLearningAndEncryption(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp()
        self.patches = [mock.patch.object(config, "DATABASE_PATH", os.path.join(folder, "t.db")),
                        mock.patch.object(config, "CAPTURE_CRITICAL", True)]
        for p in self.patches:
            p.start()
        db.init_db()
        self.teacher = db.get_user_by_email(db.DEFAULT_ACCOUNTS[0]["email"])
        self.class_id = db.list_classes(self.teacher["id"])[0]["id"]
        self.lesson = db.start_session(1000.0, "class", False, self.teacher["id"], self.class_id)

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def add(self, emotion="sad"):
        jpeg = b"\xff\xd8\xff\xe0 small test jpeg \xff\xd9"
        return capture_store.add_capture(self.lesson, self.class_id, self.teacher["id"], "S01", emotion, 0.8, 2, jpeg, 7,
                                         probabilities=probs(emotion, 0.8))

    def test_no_raises_only_that_emotion(self):
        before = capture_store.thresholds_now()
        self.assertEqual(set(before.values()), {0.55})
        capture_id = self.add("sad")
        capture_store.save_review_numbers(capture_id, "no")
        capture_store.raise_after_no("sad", self.teacher["id"], capture_id)
        after = capture_store.thresholds_now()
        self.assertAlmostEqual(after["sad"], 0.58)
        for emotion in ("angry", "fear", "disgust"):
            self.assertEqual(after[emotion], 0.55)

    def test_threshold_stays_within_limits(self):
        for _ in range(20):
            capture_store.raise_after_no("fear")
        self.assertEqual(capture_store.thresholds_now()["fear"], config.CAPTURE_THRESHOLD_MAX)

    def test_review_numbers_only_and_yes_rate(self):
        for answer in ("yes", "yes", "no"):
            capture_store.save_review_numbers(self.add("angry"), answer)
        with db.connect() as connection:
            row = connection.execute("SELECT * FROM capture_review_numbers").fetchone()
            columns = set(row.keys())
        self.assertEqual(columns, {"id", "reviewed_on", "class_id", "emotion", "probabilities", "answer"})
        self.assertEqual(len(eval(row["probabilities"])), 7)                    # the 7 probabilities, numbers
        angry = next(r for r in capture_store.yes_rates() if r["emotion"] == "angry")
        self.assertEqual((angry["yes"], angry["no"], angry["rate"]), (2, 1, 67))

    def test_photo_is_never_stored_unencrypted(self):
        capture_id = self.add("sad")
        with db.connect() as connection:
            stored = connection.execute("SELECT image_enc FROM critical_captures WHERE id = ?", (capture_id,)).fetchone()[0]
        self.assertFalse(bytes(stored).startswith(b"\xff\xd8"))                  # not a JPEG in the database
        self.assertNotIn(b"small test jpeg", bytes(stored))
        self.assertTrue(capture_crypto.decrypt(stored).startswith(b"\xff\xd8"))   # only the key opens it

    def test_capture_writes_no_image_file(self):
        project = config.BASE_DIR
        pattern = ["**/*.jpg", "**/*.jpeg", "**/*.png", "**/*.bmp"]
        def images():
            found = set()
            for p in pattern:
                found |= {f for f in glob.glob(os.path.join(project, p), recursive=True)
                          if "venv" not in f and "dataset" not in f}
            found |= set(glob.glob(os.path.join(tempfile.gettempdir(), "*.jpg")))
            return found
        before = images()
        # all 3 gates ON for this lesson (as at lesson start: informed, chosen by the lecturer, class allowed)
        capture_store.record_consent(self.lesson, self.teacher["id"], True, True, self.class_id, True)
        with mock.patch.object(config, "CAPTURE_RULE", "reads"):
            w = CaptureWatcher()
            w.reset(plan())
            for capture in run(w, [("sad", 0.85)] * 3):
                capture_service.save_capture(self.lesson, self.teacher["id"], self.class_id, capture)
        self.assertEqual(images() - before, set())
        self.assertEqual(capture_store.count_by_status(lesson_id=self.lesson)["pending"], 1)


class TestPanel(unittest.TestCase):
    def test_live_js_and_page(self):
        with open(os.path.join(config.BASE_DIR, "static", "js", "live_monitor.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn("renderCapturePanel", js)
        from web import i18n
        for reason in ("low_confidence", "waiting", "dark", "bright", "blurry", "small", "turned", "cooldown", "limit"):
            self.assertIsNotNone(i18n.raw(f"capstatus.reason_{reason}", "ckb"), reason)
        for gate in ("department", "class", "lesson", "demo"):
            self.assertIsNotNone(i18n.raw(f"capstatus.gate_{gate}", "ms"), gate)


if __name__ == "__main__":
    unittest.main()
