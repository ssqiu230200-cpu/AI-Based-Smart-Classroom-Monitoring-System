# Tests for core/engagement.py - engagement maths, smoothing and alert logic
# Run from the project folder:  python -m unittest discover tests -v

import unittest
from unittest import mock

import numpy as np

import config
from core.engagement import (EMOTIONS, ENGAGEMENT_MAP, AlertMonitor, class_stats,
                             is_participating, update_student)
from core.tracker import Track


def one_hot(emotion, confidence=0.9):
    """Fake model output: most of the probability on one emotion."""
    p = np.full(len(EMOTIONS), (1 - confidence) / (len(EMOTIONS) - 1))
    p[EMOTIONS.index(emotion)] = confidence
    return p


def student(emotion):
    return {"emotion": emotion, "level": ENGAGEMENT_MAP[emotion]}


def make_class(high=0, medium=0, low=0, low_emotion="sad"):
    return class_stats([student("happy")] * high + [student("neutral")] * medium
                       + [student(low_emotion)] * low)


class TestMapping(unittest.TestCase):
    def test_label_order_matches_training(self):
        self.assertEqual(EMOTIONS, ["angry", "disgust", "fear", "happy", "neutral", "sad", "surprise"])

    def test_every_emotion_has_a_level(self):
        self.assertEqual(set(ENGAGEMENT_MAP), set(EMOTIONS))

    def test_levels(self):
        self.assertEqual(ENGAGEMENT_MAP["happy"], "High")
        self.assertEqual(ENGAGEMENT_MAP["surprise"], "High")
        self.assertEqual(ENGAGEMENT_MAP["neutral"], "Medium")
        for emotion in ["sad", "angry", "fear", "disgust"]:
            self.assertEqual(ENGAGEMENT_MAP[emotion], "Low")

    def test_participating(self):
        self.assertTrue(is_participating("High"))
        self.assertTrue(is_participating("Medium"))
        self.assertFalse(is_participating("Low"))


class TestClassStats(unittest.TestCase):
    def test_example_from_design(self):
        # 24 students: High 9, Medium 8, Low 7
        stats = make_class(high=9, medium=8, low=7)
        self.assertEqual(stats["total"], 24)
        self.assertEqual(stats["participating"], 17)
        self.assertEqual(stats["not_participating"], 7)
        self.assertAlmostEqual(stats["engagement_pct"], (9 + 0.5 * 8) / 24 * 100)   # 54.2%
        self.assertAlmostEqual(stats["low_share_pct"], 7 / 24 * 100)                # 29.2%
        self.assertAlmostEqual(stats["participating_pct"], 17 / 24 * 100)           # 70.8%

    def test_all_high_and_all_low(self):
        self.assertEqual(make_class(high=5)["engagement_pct"], 100)
        self.assertEqual(make_class(low=5)["engagement_pct"], 0)
        self.assertEqual(make_class(medium=5)["engagement_pct"], 50)

    def test_no_students(self):
        stats = make_class()
        self.assertEqual(stats["total"], 0)
        self.assertEqual(stats["engagement_pct"], 0)
        self.assertEqual(stats["low_share_pct"], 0)
        self.assertIsNone(stats["most_common_emotion"])

    def test_most_common_emotion(self):
        stats = make_class(high=3, medium=8, low=2)
        self.assertEqual(stats["most_common_emotion"], "neutral")
        self.assertEqual(stats["most_common_count"], 8)
        self.assertEqual(stats["emotion_counts"]["happy"], 3)
        self.assertEqual(sum(stats["emotion_counts"].values()), 13)


class TestSmoothing(unittest.TestCase):
    """The window rule (average of the last 10). Step H's EMA rule: tests/test_step_h.py."""

    def setUp(self):
        patcher = mock.patch.object(config, "SMOOTHING", "window")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_one_odd_frame_does_not_flip_the_label(self):
        track = Track(1, (0, 0, 50, 50))
        for _ in range(5):
            update_student(track, one_hot("happy"))
        state = update_student(track, one_hot("sad"))
        self.assertEqual(state["emotion"], "happy")

    def test_label_changes_when_emotion_really_changes(self):
        track = Track(1, (0, 0, 50, 50))
        for _ in range(10):
            update_student(track, one_hot("happy"))
        for _ in range(6):
            state = update_student(track, one_hot("sad"))
        self.assertEqual(state["emotion"], "sad")
        self.assertFalse(state["participating"])

    def test_history_keeps_only_last_window(self):
        track = Track(1, (0, 0, 50, 50))
        for _ in range(25):
            update_student(track, one_hot("neutral"))
        self.assertEqual(len(track.history), 10)

    def test_engaged_percent_of_session(self):
        track = Track(1, (0, 0, 50, 50))
        for _ in range(10):
            update_student(track, one_hot("happy"))
        for _ in range(10):
            state = update_student(track, one_hot("sad"))
        # Smoothing keeps the label "happy" for the first 5 sad frames -> 15 of 20 participating
        self.assertAlmostEqual(state["engaged_pct"], 75)


class TestAlerts(unittest.TestCase):
    def setUp(self):
        self.monitor = AlertMonitor(threshold=25, trigger_seconds=30)
        self.low = make_class(high=9, medium=8, low=7)    # 29% low -> above 25%
        self.ok = make_class(high=12, medium=8, low=4)    # 17% low -> below 25%

    def run_seconds(self, stats, start, end):
        """Calls the monitor once per second from start to end (inclusive)."""
        events = []
        for t in range(start, end + 1):
            event = self.monitor.update(t, stats)
            if event:
                events.append((t, event))
        return events

    def test_no_alert_below_threshold(self):
        self.assertEqual(self.run_seconds(self.ok, 0, 120), [])

    def test_no_alert_before_trigger_time(self):
        self.assertEqual(self.run_seconds(self.low, 0, 29), [])
        self.assertIsNone(self.monitor.active_alert)

    def test_alert_starts_after_trigger_time(self):
        events = self.run_seconds(self.low, 0, 40)
        self.assertEqual(events, [(30, "started")])
        alert = self.monitor.active_alert
        self.assertEqual(alert.started_at, 0)
        self.assertAlmostEqual(alert.peak_low_pct, 7 / 24 * 100)
        self.assertEqual(alert.peak_not_participating, 7)
        self.assertEqual(alert.main_emotion, "sad")

    def test_alert_resolves_when_back_below(self):
        self.run_seconds(self.low, 0, 50)
        events = self.run_seconds(self.ok, 51, 60)
        self.assertEqual(events, [(51, "resolved")])
        alert = self.monitor.alerts[0]
        self.assertEqual(alert.status, "Resolved")
        self.assertEqual(alert.duration(now=999), 51)

    def test_short_dip_resets_the_timer(self):
        self.run_seconds(self.low, 0, 20)
        self.run_seconds(self.ok, 21, 21)                     # back below for one second
        self.assertEqual(self.run_seconds(self.low, 22, 50), [])   # only 28 s above again
        self.assertEqual(self.run_seconds(self.low, 51, 52), [(52, "started")])

    def test_exactly_at_threshold_is_not_above(self):
        at_threshold = make_class(high=3, low=1)              # exactly 25%
        self.assertEqual(self.run_seconds(at_threshold, 0, 100), [])

    def test_threshold_change_applies_live(self):
        self.run_seconds(self.ok, 0, 10)                      # 17% low, threshold 25%: no alert
        self.monitor.threshold = 10
        self.monitor.trigger_seconds = 5
        self.assertEqual(self.run_seconds(self.ok, 11, 20), [(16, "started")])

    def test_peak_and_main_emotion_are_updated(self):
        self.run_seconds(self.low, 0, 35)
        worse = make_class(high=4, medium=4, low=16, low_emotion="angry")
        self.run_seconds(worse, 36, 100)
        alert = self.monitor.active_alert
        self.assertAlmostEqual(alert.peak_low_pct, 16 / 24 * 100)
        self.assertEqual(alert.peak_at, 36)
        self.assertEqual(alert.main_emotion, "angry")

    def test_several_alerts_in_one_session(self):
        for start in (0, 100, 200):
            self.run_seconds(self.low, start, start + 40)
            self.run_seconds(self.ok, start + 41, start + 60)
        self.assertEqual(len(self.monitor.alerts), 3)
        self.assertTrue(all(a.status == "Resolved" for a in self.monitor.alerts))

    def test_no_faces_does_not_alert(self):
        self.assertEqual(self.run_seconds(make_class(), 0, 100), [])


if __name__ == "__main__":
    unittest.main()
