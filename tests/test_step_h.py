# Tests for the final upgrade Part 4 (Step H): faster and fewer false results
#   8. EMA smoothing over about EMA_SECONDS ("window" = as before)
#   9. quality gate: too dark / blurry -> no emotion in that frame, the head still counts, share shown in "Why?"
#  10. temperature scaling per model (order of the emotions never changes)
#  11. confirmation: both models agree + sure + for CONFIRM_SECONDS -> counts for the alert / capture
#  12. false capture rate = the lecturer said No / all reviewed
# Run from the project folder:  python -m unittest tests.test_step_h -v

import json
import os
import unittest
from unittest import mock

import numpy as np

import config
from models import classifier as classifier_module
from core import explain
from models.classifier import temper
from core.engagement import (EMOTIONS, AlertMonitor, class_stats, confirm_step, ema_update, student_state,
                             update_student)
from core.engine import timeline_record
from core.quality import face_quality
from core.tracker import Track
from tests.test_capture_database import PHOTO, DatabaseTestCase
from tests.test_ensemble_pose import FakeModel
from web import capture_store


def one_hot(emotion, sure=1.0):
    """sure = probability of this emotion; the rest is spread over the others."""
    row = np.full(len(EMOTIONS), (1 - sure) / (len(EMOTIONS) - 1))
    row[EMOTIONS.index(emotion)] = sure
    return row


class TestEMA(unittest.TestCase):
    def test_formula_with_the_clock(self):
        track = Track(1, (0, 0, 100, 100))
        with mock.patch.multiple(config, SMOOTHING="ema", EMA_SECONDS=2.0):
            ema_update(track, one_hot("happy"), now=10.0)
            ema_update(track, one_hot("sad"), now=12.0)          # 2 s later: a = 1 - e^-1 = 63%
        happy, sad = EMOTIONS.index("happy"), EMOTIONS.index("sad")
        self.assertAlmostEqual(track.ema[sad], 1 - np.exp(-1))
        self.assertAlmostEqual(track.ema[happy], np.exp(-1))

    def test_reacts_faster_than_the_window(self):
        def answers_until_sad(mode):
            track = Track(1, (0, 0, 100, 100))
            with mock.patch.object(config, "SMOOTHING", mode):
                for i in range(10):
                    update_student(track, one_hot("happy"), now=i * 0.5)
                for n in range(1, 11):
                    if update_student(track, one_hot("sad"), now=(9 + n) * 0.5)["emotion"] == "sad":
                        return n
        self.assertLess(answers_until_sad("ema"), answers_until_sad("window"))

    def test_one_odd_answer_does_not_flip_the_label(self):
        track = Track(1, (0, 0, 100, 100))
        with mock.patch.object(config, "SMOOTHING", "ema"):
            for i in range(5):
                update_student(track, one_hot("happy"), now=i * 0.5)
            self.assertEqual(update_student(track, one_hot("sad"), now=2.5)["emotion"], "happy")

    def test_window_mode_is_as_before(self):
        track = Track(1, (0, 0, 100, 100))
        with mock.patch.object(config, "SMOOTHING", "window"):
            for emotion in ("happy", "happy", "sad"):
                state = update_student(track, one_hot(emotion))
            self.assertAlmostEqual(state["confidence"], 100 * 2 / 3)


class TestQualityGate(unittest.TestCase):
    def setUp(self):
        self.sharp = np.random.default_rng(0).integers(60, 200, (60, 60)).astype(np.uint8)

    def test_good_face_passes(self):
        with mock.patch.object(config, "QUALITY_GATE", True):
            self.assertIsNone(face_quality(self.sharp, (0, 0, 60, 60)))

    def test_dark_and_blurry(self):
        with mock.patch.object(config, "QUALITY_GATE", True):
            self.assertEqual(face_quality((self.sharp * 0.1).astype(np.uint8), (0, 0, 60, 60)), "dark")
            dim = (self.sharp * 0.3).astype(np.uint8)                    # dim but readable (my CNN still reads it)
            self.assertIsNone(face_quality(dim, (0, 0, 60, 60)))
            self.assertEqual(face_quality(np.full((60, 60), 120, np.uint8), (0, 0, 60, 60)), "blurry")

    def test_far_sharp_face_is_not_called_blurry(self):
        with mock.patch.object(config, "QUALITY_GATE", True):
            self.assertIsNone(face_quality(self.sharp[:24, :24], (0, 0, 24, 24)))   # measured at its own size

    def test_switch_off(self):
        with mock.patch.object(config, "QUALITY_GATE", False):
            self.assertIsNone(face_quality(np.zeros((60, 60), np.uint8), (0, 0, 60, 60)))

    def test_share_in_class_numbers_and_why(self):
        with mock.patch.multiple(config, QUALITY_GATE=True, CONFIRM_GATE=False):
            tracks = [Track(n, (0, 0, 100, 100)) for n in range(1, 5)]
            for track, low in zip(tracks, (True, False, False, False)):
                update_student(track, one_hot("happy"))
                track.low_quality = "dark" if low else None
            stats = class_stats([student_state(t) for t in tracks])
            self.assertEqual(stats["low_quality"], 1)
            record = timeline_record(1000.0, stats)
            numbers = explain.reason_numbers([dict(record, time=1000.0 - i) for i in range(10)], 1000.0)
            self.assertEqual(numbers["low_quality_pct"], 25.0)


class TestTemperature(unittest.TestCase):
    def test_temper(self):
        p = np.array([[0.7, 0.2, 0.1, 0, 0, 0, 0]], float)
        self.assertTrue(np.array_equal(temper(p, 1.0), p))
        softer, sharper = temper(p, 2.0), temper(p, 0.5)
        self.assertLess(softer[0, 0], 0.7)
        self.assertGreater(sharper[0, 0], 0.7)
        for q in (softer, sharper):
            self.assertAlmostEqual(q.sum(), 1.0)
            self.assertEqual(int(q.argmax()), 0)                     # the top emotion never changes

    def test_each_model_its_own_temperature(self):
        clf = classifier_module.EmotionClassifier.__new__(classifier_module.EmotionClassifier)
        clf.labels, clf.mode, clf.partner_key = EMOTIONS, "ensemble_pose", "v4b"
        clf._run_model, clf._run_v4, clf._run_far = FakeModel("happy"), FakeModel("sad"), None
        with mock.patch.multiple(config, TEMPERATURE_SCALING=True, TEMPERATURES={"v3": 2.0, "v4b": 1.0}):
            clf.predict(np.zeros((100, 100, 3), np.uint8), [(0, 0, 50, 50)], yaws=[0])
        v3, partner = clf.last_parts
        self.assertLess(v3[0].max(), 1.0)                            # v3 softened by T = 2
        self.assertAlmostEqual(partner[0].max(), 1.0)                # v4b unchanged by T = 1

    def test_settings_from_the_measurement(self):
        with open(os.path.join(config.BASE_DIR, "results", "step_h.json")) as f:
            measured = json.load(f)["temperature"]["models"]
        for name in ("v3", "v4b"):
            self.assertEqual(config.TEMPERATURES[name], measured[name]["T"])


class TestConfirmation(unittest.TestCase):
    def run_answers(self, v3, partner, seconds, step=0.5):
        track = Track(1, (0, 0, 100, 100))
        with mock.patch.multiple(config, CONFIRM_GATE=True, CONFIRM_MIN_CONFIDENCE=0.5, CONFIRM_SECONDS=2.0):
            for i in range(int(seconds / step) + 1):
                mixed = 0.3 * v3 + 0.7 * partner
                confirm_step(track, i * step, v3, partner, mixed)
                update_student(track, mixed, now=i * step)
            return track, student_state(track)

    def test_agree_sure_and_long_enough(self):
        track, state = self.run_answers(one_hot("sad", 0.8), one_hot("sad", 0.8), seconds=2.0)
        self.assertEqual((track.confirmed_emotion, track.confirmed_level), ("sad", "Low"))
        self.assertTrue(state["alert_low"])
        self.assertEqual(state["confirmed_emotion"], "sad")

    def test_too_short(self):
        track, state = self.run_answers(one_hot("sad", 0.8), one_hot("sad", 0.8), seconds=1.5)
        self.assertIsNone(track.confirmed_emotion)
        self.assertFalse(state["alert_low"])

    def test_models_disagree(self):
        track, state = self.run_answers(one_hot("happy", 0.8), one_hot("sad", 0.8), seconds=5)
        self.assertEqual(state["level"], "Low")                       # the mix says sad ...
        self.assertIsNone(track.confirmed_level)                      # ... but v3 says happy: not confirmed
        self.assertFalse(state["alert_low"])

    def test_not_sure(self):
        track, _ = self.run_answers(one_hot("sad", 0.4), one_hot("sad", 0.4), seconds=5)
        self.assertIsNone(track.confirmed_emotion)

    def test_same_level_other_emotion(self):
        track, state = self.run_answers(one_hot("fear", 0.8), one_hot("sad", 0.8), seconds=5)
        self.assertIsNone(track.confirmed_emotion)                    # no capture: the emotion is not agreed
        self.assertEqual(track.confirmed_level, "Low")                # but both say Low: counts for the alert
        self.assertTrue(state["alert_low"])

    def test_alert_uses_confirmed_share_only(self):
        with mock.patch.multiple(config, CONFIRM_GATE=True, FAR_FACE_EMOTION=False):
            sure = self.run_answers(one_hot("sad", 0.8), one_hot("sad", 0.8), seconds=3)[1]
            unsure = self.run_answers(one_hot("happy", 0.8), one_hot("sad", 0.8), seconds=3)[1]
            happy = self.run_answers(one_hot("happy", 0.8), one_hot("happy", 0.8), seconds=3)[1]
            stats = class_stats([sure, unsure, happy, happy])
        self.assertEqual(stats["low_share_pct"], 50.0)                # shown on the dashboard as before
        self.assertEqual(stats["alert_low_pct"], 25.0)                # only the confirmed one counts for the alert
        monitor = AlertMonitor(threshold=30, trigger_seconds=0)
        self.assertIsNone(monitor.update(0, stats))                   # 25% is not above 30%: no alert

    def test_unchecked_tracks_as_before(self):
        track = Track(1, (0, 0, 100, 100))
        with mock.patch.object(config, "CONFIRM_GATE", True):
            state = update_student(track, one_hot("sad"))
        self.assertTrue(state["alert_low"])                           # demo mode / tools: no models to compare
        self.assertEqual(state["confirmed_emotion"], "sad")

    def test_switch_off_as_before(self):
        with mock.patch.object(config, "CONFIRM_GATE", False):
            state = update_student(Track(1, (0, 0, 100, 100)), one_hot("sad"))
            self.assertNotIn("alert_low", state)
            self.assertNotIn("alert_low_pct", class_stats([state]))


class TestFalseCaptureRate(DatabaseTestCase):
    def test_no_divided_by_all_reviewed(self):
        ids = [capture_store.add_capture(self.lesson, 1, self.teacher["id"], f"S0{n}", "sad", 0.8, 2, PHOTO, 7)
               for n in range(1, 6)]
        for capture_id, answer in zip(ids, ("accepted", "accepted", "accepted", "rejected")):
            capture_store.set_review(capture_id, answer, self.teacher["id"])
        o = capture_store.review_stats()["overall"]
        self.assertEqual((o["reviewed"], o["rejected"], o["false_rate"], o["precision"]), (4, 1, 25, 75))

    def test_nothing_reviewed(self):
        self.assertIsNone(capture_store.review_stats()["overall"]["false_rate"])


class TestTexts(unittest.TestCase):
    def test_three_languages(self):
        for lang in ("en", "ckb", "ms"):
            with open(os.path.join(config.BASE_DIR, "translations", f"{lang}.json"), encoding="utf-8") as f:
                texts = json.load(f)
            for key in ("explain.quality_row", "explain.low_quality_pct", "capture.false_capture_rate"):
                self.assertIn(key, texts, (lang, key))


if __name__ == "__main__":
    unittest.main()
