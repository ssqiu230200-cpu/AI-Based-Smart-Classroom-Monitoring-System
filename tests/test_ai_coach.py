# Job 3 + Job 6 (2026-11-23): the always-on AI Coach panel and the 3 estimated learning states.
#  - learning states: distracted > 10 s looking away, possibly bored > 60 s neutral + down/away (not group/quiz),
#    possibly confused > 5 s sad/fear/surprise while facing; class % only; a face that leaves is forgotten
#  - AI Coach: never empty (too little data -> says so), refreshes every 30 s, level + bars + 1 + 2 tips with a type,
#    confused -> example, bored -> activity, distracted -> question; variety; 👍/👎 saved with engagement before /
#    5 min after; useful + better after is preferred; "Most helpful tips" in the lesson report; fast
# Run from the project folder:  python -m unittest tests.test_ai_coach -v

import time
import unittest

from core import learning_states
from core.ai_coach import AFTER_SECONDS, AICoach, TIPS
from core.learning_states import LearningStates, class_pct
from tests.test_capture_database import DatabaseTestCase
from web import lesson_report
from database import db


def face(sid, emotion, head):
    return {"id": sid, "emotion": emotion, "head": head, "emotion_readable": True}


def timeline(start, seconds, emotions, states=None, engagement=60, total=10, head=None):
    """Per-second class records (like the engine's timeline)."""
    out = []
    for i in range(seconds):
        r = {"time": start + i, "total": total, "high": 4, "medium": 3, "low": 3, "engagement_pct": engagement,
             "low_share_pct": 20, "emotion_counts": dict(emotions)}
        if states:
            r["states"] = dict(states, faces=total)
        if head:
            r["head_counts"] = dict(head)
        out.append(r)
    return out


class TestLearningStates(unittest.TestCase):
    def test_distracted_after_10_seconds(self):
        ls = LearningStates()
        for t in range(0, 11):
            counts = ls.update(100 + t, [face("S01", "happy", "side")])
        self.assertEqual(counts["distracted"], 0)                  # exactly 10 s: not yet
        self.assertEqual(ls.update(111.5, [face("S01", "happy", "side")])["distracted"], 1)
        self.assertEqual(ls.update(112, [face("S01", "happy", "facing")])["distracted"], 0)   # looks back: reset

    def test_possibly_bored_after_60_seconds_not_in_group_work(self):
        ls = LearningStates()
        ls.update(0, [face("S02", "neutral", "down")])
        self.assertEqual(ls.update(59, [face("S02", "neutral", "down")])["bored"], 0)
        self.assertEqual(ls.update(61, [face("S02", "neutral", "down")])["bored"], 1)
        group = LearningStates()
        group.update(0, [face("S02", "neutral", "down")], "group")
        self.assertEqual(group.update(61, [face("S02", "neutral", "down")], "group")["bored"], 0)

    def test_possibly_confused_after_5_seconds_facing(self):
        ls = LearningStates()
        for emotion in ("sad", "fear", "surprise"):
            ls.reset()
            ls.update(0, [face("S03", emotion, "facing")])
            self.assertEqual(ls.update(5.5, [face("S03", emotion, "facing")])["confused"], 1, emotion)
        ls.reset()
        ls.update(0, [face("S03", "sad", "side")])
        self.assertEqual(ls.update(6, [face("S03", "sad", "side")])["confused"], 0)        # not facing

    def test_left_face_is_forgotten_and_no_head_no_state(self):
        ls = LearningStates()
        ls.update(0, [face("S04", "happy", "side")])
        ls.update(5, [])
        self.assertEqual(ls.since, {})
        self.assertEqual(ls.update(20, [{"id": "S05", "emotion": "sad"}])["faces"], 0)

    def test_class_percent(self):
        records = [{"states": {"faces": 10, "distracted": 2, "bored": 1, "confused": 0}},
                   {"states": {"faces": 10, "distracted": 4, "bored": 1, "confused": 2}}]
        self.assertEqual(class_pct(records), {"distracted": 30.0, "bored": 10.0, "confused": 10.0})
        self.assertIsNone(class_pct([{"total": 3}]))


class TestAICoachPanel(unittest.TestCase):
    def setUp(self):
        self.coach = AICoach()
        self.coach.reset(1000.0)

    def test_never_empty_too_little_data(self):
        panel = self.coach.update(1005, timeline(1000, 3, {"happy": 5}))
        self.assertTrue(panel["too_little"])
        self.assertIn("Too little data", panel["text"])

    def test_refresh_every_30_seconds_with_level_bars_and_three_tips(self):
        tl = timeline(1000, 100, {"happy": 6, "neutral": 4})
        first = self.coach.update(1099, tl)
        self.assertEqual(self.coach.update(1110, tl), first)                   # 11 s later: the same panel
        self.assertIsNot(self.coach.update(1130, tl), first)                   # 31 s later: rebuilt
        self.assertIn(first["level"], ("Good", "Watch", "Act"))
        self.assertEqual(len(first["mix"]), 7)
        self.assertEqual(len(first["extras"]), 2)
        for tip in [first["main"], *first["extras"]]:
            self.assertIn(tip["id"], TIPS)
            self.assertIn(tip["type"], ("question", "example", "slow", "pause", "group", "keep"))

    def test_states_lead_the_tip(self):
        for state, kind in (("confused", "example"), ("bored", "group"), ("distracted", "question")):
            coach = AICoach()
            coach.reset(1000.0)
            states = {"distracted": 0, "bored": 0, "confused": 0}
            states[state] = 4                                                      # 40% of 10 faces
            panel = coach.update(1099, timeline(1000, 100, {"happy": 5, "neutral": 5}, states=states))
            self.assertEqual(panel["situation"], state)
            self.assertEqual(panel["main"]["type"], kind, state)
            self.assertAlmostEqual(panel["states"][state], 40.0)

    def test_variety_main_tip_changes(self):
        tl = timeline(1000, 400, {"happy": 5, "neutral": 5})
        mains = [self.coach.update(1100 + 31 * i, tl)["main"]["id"] for i in range(3)]
        self.assertNotEqual(mains[0], mains[1])

    def test_feedback_before_after_and_preference(self):
        tl = timeline(600, 400, {"happy": 5, "neutral": 5}, engagement=50)
        panel = self.coach.update(999, tl)
        record = self.coach.feedback(999, tl, panel["main"]["id"], "useful")
        self.assertEqual((record["answer"], record["engagement_before"], record["engagement_after"]), ("useful", 50, None))
        self.assertIsNone(self.coach.feedback(999, tl, "no_such_tip", "useful"))
        later = tl + timeline(1000, AFTER_SECONDS + 2, {"happy": 8, "neutral": 2}, engagement=70)
        self.coach.update(999 + AFTER_SECONDS + 1, later)
        results = self.coach.take_results()
        self.assertEqual(results[0]["engagement_after"], 70)
        self.assertEqual(self.coach.scores[panel["main"]["id"]], 1.5)          # useful + better after

    def test_fast(self):
        tl = timeline(0, 1000, {"happy": 3, "neutral": 4, "sad": 3}, states={"distracted": 1, "bored": 1, "confused": 1},
                      head={"facing": 6, "down": 2, "side": 2})
        start = time.perf_counter()
        for i in range(20):
            self.coach.update(999 + 31 * i, tl)
        self.assertLess((time.perf_counter() - start) / 20, 0.05)              # well under 50 ms every 30 s


class TestSavedAnswers(DatabaseTestCase):
    def test_saved_numbers_scores_and_report(self):
        start = time.time() - 900
        lesson = db.start_session(start, "DEMO101", False, self.teacher["id"], 1, True)
        for i in range(0, 600, 10):
            db.add_record(lesson, {"time": start + i, "total": 5, "high": 3, "medium": 1, "low": 1,
                                   "engagement_pct": 60, "low_share_pct": 20, "emotion_counts": {"happy": 3, "neutral": 2}})
        for m in range(10):
            db.add_minute(lesson, {"time": start + 60 * m, "students_detected": 5, "high_count": 3, "medium_count": 1,
                                   "low_count": 1, "low_share": 20, "engagement_pct": 60,
                                   "emotions": {"happy": 3, "neutral": 2},
                                   "states": {"distracted": 20.0, "bored": 0.0, "confused": 10.0}})
        record = {"time": start + 100, "tip_id": "give_example", "tip_type": "example", "answer": "useful",
                  "situation": "confused", "level": "Watch", "engagement_before": 50.0, "engagement_after": None}
        db.save_coach_tip_feedback(lesson, record)
        db.save_coach_tip_after(lesson, dict(record, engagement_after=58.0))
        db.save_coach_tip_feedback(lesson, dict(record, time=start + 200, tip_id="recap", tip_type="slow",
                                                answer="not_useful"))
        db.end_session(lesson, start + 600)
        with db.connect() as connection:
            db.add_missing_summaries(connection)
        self.assertEqual(db.coach_tip_scores(self.teacher["id"]), {"give_example": 1.5, "recap": -1})
        report = lesson_report.build_report(lesson, self.teacher["id"])
        self.assertEqual(report["helpful_tips"][0]["tip_id"], "give_example")
        self.assertEqual(report["helpful_tips"][0]["change"], 8.0)
        self.assertEqual(report["states"], {"distracted": 20.0, "bored": 0.0, "confused": 10.0})
        row = next(r for r in lesson_report.lesson_rows(self.teacher["id"]) if r["id"] == lesson)
        self.assertEqual(row["states"]["distracted"], 20.0)
        with db.connect() as connection:                                    # numbers + fixed words only
            columns = [c["name"] for c in connection.execute("PRAGMA table_info(coach_tip_feedback)")]
        self.assertEqual(columns, ["id", "session_id", "time", "tip_id", "tip_type", "situation", "level", "answer",
                                   "engagement_before", "engagement_after"])


if __name__ == "__main__":
    unittest.main()
