# Tests for core/advisor.py - the AI teaching assistant's decisions
# Run from the project folder:  python -m unittest discover tests -v

import os
import tempfile
import time
import unittest

import config
from core.advisor import ADVICE, STEADY_ACTIONS, Advisor, summarize
from core.engagement import ENGAGEMENT_MAP
from database import db
from web.history import SessionSaver, alerts_report


def second(t, **counts):
    """One per-second record for a class with these emotion counts, e.g. second(5, happy=10, sad=4)."""
    total = sum(counts.values())
    levels = {"High": 0, "Medium": 0, "Low": 0}
    for emotion, count in counts.items():
        levels[ENGAGEMENT_MAP[emotion]] += count
    return {"time": float(t), "total": total, "high": levels["High"], "medium": levels["Medium"],
            "low": levels["Low"], "emotion_counts": counts,
            "engagement_pct": 100 * (levels["High"] + 0.5 * levels["Medium"]) / total if total else 0,
            "low_share_pct": 100 * levels["Low"] / total if total else 0}


def lesson(*parts):
    """parts: (seconds, counts) - builds a timeline, one record per second."""
    timeline, t = [], 0
    for seconds, counts in parts:
        for _ in range(seconds):
            timeline.append(second(t, **counts))
            t += 1
    return timeline


def keys(insights):
    return {i["key"] for i in insights}


def advise(timeline):
    advisor = Advisor()
    advisor.update(timeline[-1]["time"], timeline)
    return advisor


ENGAGED = dict(happy=12, surprise=2, neutral=8, sad=2)          # ~68% engagement, 8% low
SAD = dict(happy=4, neutral=8, sad=10, fear=2)                  # 42% sad
WORRIED = dict(happy=6, neutral=10, sad=3, fear=5)              # 21% fear
FRUSTRATED = dict(happy=6, neutral=10, angry=4, disgust=1, sad=3)   # 21% angry/disgust
PASSIVE = dict(neutral=17, happy=2, sad=3, fear=1, angry=1)     # 71% neutral, 8% engaged
VERY_ENGAGED = dict(happy=16, surprise=2, neutral=5, sad=1)      # 85% engagement


class TestRules(unittest.TestCase):
    def test_no_advice_without_enough_data(self):
        self.assertEqual(advise(lesson((15, SAD))).current, [])          # only 15 s

    def test_no_advice_without_faces(self):
        self.assertEqual(advise(lesson((90, dict()))).current, [])       # nobody in front of the camera

    def test_one_face_is_enough(self):
        # Testing on a laptop webcam: one sad face for a minute -> real advice
        self.assertIn("low_mood", keys(advise(lesson((90, dict(sad=1)))).current))

    def test_steady_advice_fits_the_main_emotion(self):
        # One calm, neutral face: no special situation, but still advice from the real data
        insights = advise(lesson((90, dict(neutral=1)))).current
        self.assertEqual(keys(insights), {"steady"})
        self.assertIn("neutral (100%)", insights[0]["message"])
        self.assertIn("calm and focused", insights[0]["actions"][0])
        self.assertEqual(insights[0]["saved_key"], "steady:neutral")

    def test_sad_class(self):
        insights = advise(lesson((90, SAD))).current
        self.assertIn("low_mood", keys(insights))
        self.assertEqual(insights[0]["severity"], "warning")               # most important first
        self.assertIn("42%", insights[0]["message"])

    def test_worried_class(self):
        self.assertIn("anxiety", keys(advise(lesson((90, WORRIED))).current))

    def test_frustrated_class(self):
        self.assertIn("frustration", keys(advise(lesson((90, FRUSTRATED))).current))

    def test_passive_class(self):
        self.assertIn("passive", keys(advise(lesson((200, PASSIVE))).current))

    def test_engaged_class_gets_positive_feedback_only(self):
        insights = advise(lesson((90, VERY_ENGAGED))).current
        self.assertEqual(keys(insights), {"engaged"})
        self.assertEqual(insights[0]["severity"], "positive")

    def test_engagement_dropping(self):
        found = keys(advise(lesson((150, VERY_ENGAGED), (90, PASSIVE))).current)
        self.assertIn("dropping", found)

    def test_engagement_recovering(self):
        found = keys(advise(lesson((150, PASSIVE), (90, VERY_ENGAGED))).current)
        self.assertIn("recovering", found)

    def test_fewer_faces(self):
        found = keys(advise(lesson((120, ENGAGED), (90, dict(happy=6, neutral=6)))).current)
        self.assertIn("fewer_faces", found)

    def test_every_insight_explains_why(self):
        for insight in advise(lesson((90, SAD))).current:
            self.assertTrue(insight["why"].startswith("Based on the last"))
            self.assertTrue(insight["actions"])

    def test_every_rule_has_advice(self):
        for key, advice in ADVICE.items():
            self.assertIn(advice["severity"], ("warning", "attention", "info", "positive"))
            if key != "steady":                       # steady takes its actions from STEADY_ACTIONS
                self.assertTrue(advice["actions"], key)
        for emotion in ["angry", "disgust", "fear", "happy", "neutral", "sad", "surprise"]:
            self.assertTrue(STEADY_ACTIONS[emotion], emotion)

    def test_no_medical_words(self):
        text = " ".join(a["title"] + " ".join(a["actions"]) for a in ADVICE.values()).lower()
        for word in ["depress", "disorder", "diagnos", "anxiety disorder"]:
            self.assertNotIn(word, text)


class TestNotifications(unittest.TestCase):
    def test_new_advice_is_given_once_then_waits(self):
        timeline = lesson((300, SAD))
        advisor = Advisor()
        given = []
        for t in range(25, 300):
            given += advisor.update(float(t), timeline[:t + 1])
        sad_times = [i["time"] for i in given if i["key"] == "low_mood"]
        self.assertEqual(len(sad_times), 2)                                 # at the start and 3 min later
        self.assertGreaterEqual(sad_times[1] - sad_times[0], 180)

    def test_reset_for_new_session(self):
        advisor = advise(lesson((90, SAD)))
        advisor.reset()
        self.assertEqual((advisor.current, advisor.history), ([], []))

    def test_summary_numbers(self):
        s = summarize(lesson((90, SAD)), 89.0)
        self.assertEqual(s["students"], 24)
        self.assertAlmostEqual(s["shares"]["sad"], 10 / 24)


class TestSavedAdvice(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.real_db_path = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()

    def tearDown(self):
        config.DATABASE_PATH = self.real_db_path
        self.folder.cleanup()

    def test_advice_is_saved_and_shown_on_alerts_page(self):
        saver = SessionSaver()
        saver("session_started", {"started_at": time.time() - 100, "class_name": "Class 1", "demo": False})
        insight = advise(lesson((90, SAD))).current[0]
        saver("insight", insight)
        report = alerts_report(saver.session_id, threshold=25)
        self.assertEqual(len(report["insights"]), 1)
        self.assertEqual(report["insights"][0]["title"], ADVICE["low_mood"]["title"])
        self.assertEqual(report["insights"][0]["actions"], ADVICE["low_mood"]["actions"])

    def test_steady_advice_is_shown_again_with_its_actions(self):
        saver = SessionSaver()
        saver("session_started", {"started_at": time.time() - 100, "class_name": "Class 1", "demo": False})
        saver("insight", advise(lesson((90, dict(neutral=1)))).current[0])
        shown = alerts_report(saver.session_id, threshold=25)["insights"]
        self.assertEqual(shown[0]["key"], "steady:neutral")
        self.assertEqual(shown[0]["actions"], STEADY_ACTIONS["neutral"])

    def test_one_happy_face_is_engaged(self):
        self.assertEqual(keys(advise(lesson((90, dict(happy=1)))).current), {"engaged"})

    def test_disengaged_class_is_never_called_fine(self):
        # 40% low engagement but happy is the most common emotion: must not get "good mood" advice
        mixed = dict(happy=6, neutral=4, sad=3, fear=2, angry=2, disgust=1)      # 8 of 18 low = 44%
        found = keys(advise(lesson((90, mixed))).current)
        self.assertIn("low_engagement", found)
        self.assertNotIn("steady", found)

    def test_passive_needs_3_minutes_of_data(self):
        self.assertNotIn("passive", keys(advise(lesson((90, PASSIVE))).current))


if __name__ == "__main__":
    unittest.main()
