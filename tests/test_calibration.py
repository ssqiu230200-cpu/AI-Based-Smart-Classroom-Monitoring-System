# Tests for upgrade Step C: learns from the lecturer (feedback calibration)
#  - the rule: lowest confidence limit with >= 75% Yes, only after enough answers, within safe limits
#  - after a Yes / No answer the emotion's limit is worked out again, saved (numbers only) and logged
#  - the next lesson's capture uses the learned limit; the head of department can reset it
#  - switched off = one limit for all emotions, exactly as before
# Run from the project folder:  python -m unittest tests.test_calibration -v

import os
import unittest
from unittest import mock

import config
from app import app
from core import calibration
from core.capture import CaptureWatcher
from core.demo import DemoEngine
from tests.test_capture_database import FETCH, HEAD, TEACHER, DatabaseTestCase
from web import capture_service, capture_store
from database import db
from web.security import login_limiter


def answers(pairs):
    """[(confidence, number of Yes, number of No), ...] -> list of (confidence, accepted)."""
    out = []
    for confidence, yes, no in pairs:
        out += [(confidence, True)] * yes + [(confidence, False)] * no
    return out


class SettingsTestCase(unittest.TestCase):
    """Fixed numbers for the rule tests (the real values may be changed in config.py)."""

    def setUp(self):
        values = {"CALIBRATION_TARGET_PRECISION": 0.75, "CALIBRATION_MIN_REVIEWS": 20, "CALIBRATION_MIN_ABOVE": 10,
                  "CALIBRATION_STEP": 0.05, "CALIBRATION_MAX_THRESHOLD": 0.90}
        for name, value in values.items():
            patch = mock.patch.object(config, name, value)
            patch.start()
            self.addCleanup(patch.stop)


class TestRule(SettingsTestCase):
    def test_too_few_answers_change_nothing(self):
        self.assertIsNone(calibration.choose_limit(answers([(0.65, 5, 14)]), 0.60))     # 19 answers

    def test_lowest_limit_with_75_percent_yes(self):
        reviews = answers([(0.62, 2, 8), (0.72, 8, 2), (0.82, 10, 0)])       # 60%: 20/30 Yes, 70%: 18/20 Yes
        result = calibration.choose_limit(reviews, 0.60)
        self.assertEqual((result["limit"], result["reached"]), (0.65, True))   # 0.65 already skips the 0.62 ones
        self.assertEqual((result["reviews"], result["precision"]), (30, 0.9))

    def test_good_answers_keep_the_normal_setting(self):
        result = calibration.choose_limit(answers([(0.61, 16, 4), (0.8, 8, 2)]), 0.60)
        self.assertEqual((result["limit"], result["precision"]), (0.60, 0.8))

    def test_never_below_the_normal_setting_or_above_the_safe_maximum(self):
        for base in (0.40, 0.60, 0.80):
            limit = calibration.choose_limit(answers([(0.95, 5, 25)]), base)["limit"]
            self.assertGreaterEqual(limit, base)
            self.assertLessEqual(limit, config.CALIBRATION_MAX_THRESHOLD)
        self.assertEqual(calibration.candidate_limits(0.60), [0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9])

    def test_not_reached_takes_the_best_limit_with_enough_answers(self):
        # 60%: 10/30 Yes, 65% and 70%: 9/20 Yes (best - the lower of the two is kept),
        # 75%+: only 5 answers above it -> cannot be judged
        reviews = answers([(0.62, 1, 9), (0.72, 6, 9), (0.85, 3, 2)])
        result = calibration.choose_limit(reviews, 0.60)
        self.assertFalse(result["reached"])
        self.assertEqual((result["limit"], result["precision"]), (0.65, 0.45))

    def test_a_few_lucky_answers_never_decide(self):
        # Only 4 answers above 85% (all Yes): too few to judge, so 85% is not chosen
        result = calibration.choose_limit(answers([(0.62, 5, 21), (0.9, 4, 0)]), 0.60)
        self.assertLess(result["limit"], 0.85)


class TestLearnsFromAnswers(SettingsTestCase, DatabaseTestCase):
    def setUp(self):
        DatabaseTestCase.setUp(self)
        SettingsTestCase.setUp(self)
        for name, value in (("CAPTURE_CRITICAL", True), ("FEEDBACK_CALIBRATION", True)):
            patch = mock.patch.object(config, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        # the answers below are made around a normal limit of 0.60 (the real default is 0.70 since Step H)
        from core import capture_rules
        patch = mock.patch.dict(capture_rules.DEFAULT_CAPTURE_SETTINGS, {"min_confidence": 0.60})
        patch.start()
        self.addCleanup(patch.stop)
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        login_limiter.failures.clear()

    def tearDown(self):
        DatabaseTestCase.tearDown(self)

    def reviewed(self, emotion, confidence, yes):
        capture_id = self.capture(emotion=emotion, confidence=confidence, anon_id=f"S{len(self.raw('SELECT id FROM critical_captures')) + 1:02d}")
        capture_store.set_review(capture_id, "accepted" if yes else "rejected", self.teacher["id"])
        return capture_id

    def lecturer_answers(self, emotion, pairs):
        for confidence, yes, no in pairs:
            for value in [True] * yes + [False] * no:
                capture_id = self.reviewed(emotion, confidence, value)
                capture_store.recalibrate(emotion, self.teacher["id"], capture_id)

    def test_limit_learned_saved_and_logged(self):
        self.lecturer_answers("fear", [(0.62, 2, 8), (0.72, 8, 2), (0.82, 10, 0)])
        learned = capture_store.learned_limits()["fear"]
        self.assertEqual((learned["new_limit"], learned["kind"]), (0.65, "learned"))
        self.assertNotIn("sad", capture_store.learned_limits())                  # each emotion on its own
        actions = [r["action"] for r in capture_store.audit_log()]
        self.assertIn("calibrate", actions)
        self.assertTrue(capture_store.verify_audit_log()["ok"])                  # hash chain still fine

    def test_numbers_only(self):
        self.lecturer_answers("fear", [(0.62, 2, 8), (0.72, 8, 2), (0.82, 10, 0)])
        with db.connect() as connection:
            kinds = {c["type"] for c in connection.execute("PRAGMA table_info(capture_calibration)")}
        self.assertLessEqual(kinds, {"INTEGER", "REAL", "TEXT"})

    def test_next_lesson_uses_the_learned_limit(self):
        self.lecturer_answers("fear", [(0.62, 2, 8), (0.72, 8, 2), (0.82, 10, 0)])
        plan = capture_service.plan_for_lesson(True, False, lecturer_chose=True)
        self.assertEqual(plan["limits"], {"fear": 0.65})
        watcher = CaptureWatcher()
        watcher.reset(plan)
        student = {"id": "S01", "emotion": "fear", "confidence": 62.0, "box": (0, 0, 120, 120)}
        frame = __import__("numpy").zeros((200, 200, 3), "uint8")
        watcher.update(0.0, [student], {"S01"}, frame, "lecture")
        self.assertNotIn("S01", watcher.streaks)                                  # 62% < learned 65%: not critical
        watcher.update(1.0, [dict(student, confidence=70.0)], {"S01"}, frame, "lecture")
        self.assertIn("S01", watcher.streaks)                                     # 70% >= 65%

    def test_review_page_answer_triggers_the_learning(self):
        for _ in range(29):
            self.reviewed("sad", 0.62, False)
        last = self.capture(emotion="sad", confidence=0.95, anon_id="S99")
        client = app.test_client()
        client.post("/login", data=TEACHER)
        client.post("/review", data={"password": TEACHER["password"]})
        answer = client.post(f"/api/captures/{last}/review", headers=FETCH, json={"answer": "yes"})
        self.assertEqual(answer.status_code, 200)
        self.assertIn("sad", capture_store.learned_limits())

    def test_head_of_department_resets(self):
        self.lecturer_answers("fear", [(0.62, 2, 8), (0.72, 8, 2), (0.82, 10, 0)])
        head = app.test_client()
        head.post("/login", data=HEAD)
        teacher = app.test_client()
        teacher.post("/login", data=TEACHER)
        self.assertEqual(teacher.post("/api/capture/calibration/reset", headers=FETCH, json={}).status_code, 403)
        answer = head.post("/api/capture/calibration/reset", headers=FETCH, json={})
        self.assertEqual(answer.get_json()["ok"], True)
        self.assertEqual(capture_store.learned_limits(), {})
        self.assertEqual(capture_store.answers_since_reset("fear"), [])          # learning starts again
        self.assertIn("calibration_reset", [r["action"] for r in capture_store.audit_log()])

    def test_settings_card_for_the_head_of_department_only(self):
        self.lecturer_answers("fear", [(0.62, 2, 8), (0.72, 8, 2), (0.82, 10, 0)])
        head = app.test_client()
        head.post("/login", data=HEAD)
        page = head.get("/settings").data.decode()
        self.assertIn('id="capture-calibration"', page)
        self.assertIn("65%", page)
        teacher = app.test_client()
        teacher.post("/login", data=TEACHER)
        self.assertNotIn('id="capture-calibration"', teacher.get("/settings").data.decode())

    def test_switched_off_nothing_changes(self):
        with mock.patch.object(config, "FEEDBACK_CALIBRATION", False):
            self.lecturer_answers("fear", [(0.62, 2, 8), (0.72, 8, 2), (0.82, 10, 0)])
            self.assertEqual(capture_store.learned_limits(), {})
            self.assertNotIn("limits", capture_service.plan_for_lesson(True, False, lecturer_chose=True))
            head = app.test_client()
            head.post("/login", data=HEAD)
            self.assertNotIn('id="capture-calibration"', head.get("/settings").data.decode())
            self.assertEqual(head.post("/api/capture/calibration/reset", headers=FETCH, json={}).status_code, 404)


class TestDefaults(unittest.TestCase):
    def test_switch_off_by_default(self):
        with open(os.path.join(config.BASE_DIR, "config.py"), encoding="utf-8") as f:
            self.assertIn("FEEDBACK_CALIBRATION = False", f.read())


if __name__ == "__main__":
    unittest.main()
