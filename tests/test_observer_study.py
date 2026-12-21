# Tests for upgrade Step D: observer study (2 observers vs emotion_only and multi_cue)
#  - accuracy, macro-F1 and Cohen's kappa (checked by hand), 2 classes and 3 levels
#  - ground truth = both observers agree (or one observer only), observer agreement kappa
#  - both rules at the same moment in the student's state; neutral white boxes for the observers
#  - Observer page + API: only a running REAL lesson, the system's answers saved but never sent back
#  - switched off = no page, no card
# Run from the project folder:  python -m unittest tests.test_observer_study -v

import os
import tempfile
import time
import unittest
from unittest import mock

import numpy as np

import config
from app import app
from core import engine as engine_module
from core.demo import DemoEngine
from core.engagement import EMOTIONS, student_state, update_student
from core.tracker import Track
from tests.test_multi_cue import project
from database import db
from web.history import SessionSaver
from web.observer_eval import cohen_kappa, evaluate, macro_f1, two_class
from web.security import login_limiter

FETCH = {"X-Requested-With": "fetch"}
TEACHER = {"email": "teacher@smartclassroom.local", "password": "tpass4821", "role": "Teacher"}


def rating(session, round_number, observer, anon_id, level, emotion_only, multi_cue, t=0.0):
    return {"session_id": session, "round": round_number, "observer": observer, "anon_id": anon_id, "rating": level,
            "system_emotion_only": emotion_only, "system_multi_cue": multi_cue, "time": t}


class TestMeasures(unittest.TestCase):
    def test_kappa_by_hand(self):
        # 10 students: the observers agree on 8. O1: 6 engaged / 4 not, O2: 4 engaged / 6 not
        first = ["engaged"] * 6 + ["not engaged"] * 4
        second = ["engaged"] * 4 + ["not engaged"] * 6
        # observed 0.8, chance (6*4 + 4*6) / 100 = 0.48 -> kappa (0.8 - 0.48) / (1 - 0.48) = 0.615
        self.assertAlmostEqual(cohen_kappa(first, second, ("engaged", "not engaged")), 0.32 / 0.52)

    def test_macro_f1_by_hand(self):
        truth = ["High", "High", "Low", "Low"]
        predicted = ["High", "Low", "Low", "Low"]
        # High: P 1, R 0.5 -> F1 0.667 · Low: P 0.667, R 1 -> F1 0.8 · Medium never appears -> left out
        self.assertAlmostEqual(macro_f1(truth, predicted, ("High", "Medium", "Low")), (2 / 3 + 0.8) / 2)

    def test_two_classes_like_the_dashboard(self):
        self.assertEqual([two_class(x) for x in ("High", "Medium", "Low")], ["engaged", "engaged", "not engaged"])


class TestEvaluate(unittest.TestCase):
    def test_consensus_of_two_observers(self):
        ratings = [rating(1, 0, "O1", "S01", "High", "High", "High"), rating(1, 0, "O2", "S01", "High", "High", "High"),
                   rating(1, 0, "O1", "S02", "Low", "Medium", "Low"), rating(1, 0, "O2", "S02", "Low", "Medium", "Low"),
                   rating(1, 0, "O1", "S03", "Medium", "Low", "Medium"), rating(1, 0, "O2", "S03", "Low", "Low", "Medium")]
        report = evaluate(ratings)
        self.assertEqual(report["truth"], "consensus of O1 and O2")
        self.assertEqual(report["agreement"]["n"], 3)
        self.assertEqual(report["agreement"]["same_level_pct"], 66.7)
        emotion_only, multi_cue = report["models"]["emotion_only"], report["models"]["multi_cue"]
        self.assertEqual(emotion_only["n"], 2)                     # S03: the observers disagree -> not used
        self.assertEqual(emotion_only["three"]["accuracy"], 50.0)  # S01 right, S02 wrong
        self.assertEqual(multi_cue["three"]["accuracy"], 100.0)
        self.assertEqual(multi_cue["two"]["kappa"], 1.0)

    def test_one_observer_only(self):
        report = evaluate([rating(1, 0, "O1", "S01", "Low", "Low", None)])
        self.assertEqual(report["truth"], "one observer only (O1)")
        self.assertIsNone(report["agreement"])
        self.assertIsNone(report["models"]["multi_cue"])           # head direction was off: no multi-cue answer
        self.assertEqual(report["models"]["emotion_only"]["n"], 1)

    def test_no_ratings(self):
        report = evaluate([])
        self.assertEqual((report["ratings"], report["models"]), (0, {"emotion_only": None, "multi_cue": None}))


class TestBothRulesAtOnce(unittest.TestCase):
    def test_state_has_both_levels(self):
        names = ("HEAD_POSE", "ENGAGEMENT_MODEL", "SIDE_FACE_SKIP")
        saved = {n: getattr(config, n) for n in names}
        try:
            config.HEAD_POSE, config.ENGAGEMENT_MODEL, config.SIDE_FACE_SKIP = True, "emotion_only", False
            track = Track(1, (0, 0, 100, 100))
            from core import head_pose
            for _ in range(5):
                head_pose.observe(track, project(0, 0))
                update_student(track, np.eye(len(EMOTIONS))[EMOTIONS.index("sad")])
            state = student_state(track)
            # sad + looking at the board: emotion only says Low, multi-cue says Medium
            self.assertEqual(state["levels"], {"emotion_only": "Low", "multi_cue": "Medium"})
            self.assertEqual(state["level"], "Low")                # the dashboard follows ENGAGEMENT_MODEL
        finally:
            for n, v in saved.items():
                setattr(config, n, v)

    def test_neutral_boxes_show_nothing_about_the_answer(self):
        frame = np.zeros((120, 200, 3), "uint8")
        state = {"id": "S03", "box": (20, 30, 60, 60), "level": "Low", "emotion": "sad"}
        engine_module.draw_student(frame, state, show_labels=True, neutral=True)
        colours = {tuple(int(v) for v in frame[30, x]) for x in range(25, 75)}    # the top edge of the box
        self.assertIn(engine_module.NEUTRAL_COLOR, colours)
        self.assertNotIn(engine_module.LEVEL_COLORS["Low"], colours)


class TestObserverPage(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()
        for name, value in (("OBSERVER_STUDY", True), ("EVALUATION_PAGE", True), ("AI_PROVIDER", "off")):
            patch = mock.patch.object(config, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.engine = DemoEngine(seed=0)
        self.engine.is_demo = False                    # stands for a real camera lesson in this test
        self.saver = SessionSaver()
        self.engine.listener = app.config["SAVER"] = self.saver
        app.config["ENGINE"] = self.engine
        app.config["TESTING"] = True
        login_limiter.failures.clear()
        self.client = app.test_client()
        self.client.post("/login", data=TEACHER)

    def tearDown(self):
        self.engine.stop_session()
        app.config["SAVER"] = None
        config.DATABASE_PATH = self.saved
        self.folder.cleanup()

    def running_lesson(self):
        # the signed-in teacher's lesson (the Start button sets this too)
        self.engine.session_meta = {"teacher_id": db.get_user_by_email(TEACHER["email"])["id"], "class_id": None}
        self.engine.start_session()
        for _ in range(50):                             # wait for the simulated students
            if self.engine.snapshot()["students"]:
                break
            time.sleep(0.1)
        return self.engine.snapshot()["students"][0]["id"]

    def test_rating_saved_with_the_systems_answer_but_not_sent_back(self):
        anon_id = self.running_lesson()
        answer = self.client.post("/api/evaluation/observe", headers=FETCH,
                                  json={"observer": "O1", "anon_id": anon_id, "rating": "Medium"})
        self.assertEqual(answer.get_json(), {"ok": True})            # nothing about the system's answer
        saved = db.list_observer_ratings()
        self.assertEqual(len(saved), 1)
        self.assertEqual((saved[0]["observer"], saved[0]["anon_id"], saved[0]["rating"]), ("O1", anon_id, "Medium"))
        self.assertIn(saved[0]["system_emotion_only"], ("High", "Medium", "Low"))
        status = self.client.get("/api/evaluation/observe/status?observer=O1").get_json()
        self.assertEqual(status["rated"], {anon_id: "Medium"})
        self.assertEqual(status["round"], 1)
        self.assertNotIn("level", str(status))                       # the observer page never gets the levels

    def test_a_correction_replaces_the_rating(self):
        anon_id = self.running_lesson()
        for level in ("High", "Low"):
            self.client.post("/api/evaluation/observe", headers=FETCH, json={"observer": "O2", "anon_id": anon_id, "rating": level})
        self.assertEqual([r["rating"] for r in db.list_observer_ratings()], ["Low"])

    def test_wrong_input_and_no_lesson(self):
        self.assertEqual(self.client.post("/api/evaluation/observe", headers=FETCH,
                                          json={"observer": "O1", "anon_id": "S01", "rating": "High"}).status_code, 400)
        self.running_lesson()
        self.assertEqual(self.client.post("/api/evaluation/observe", headers=FETCH,
                                          json={"observer": "X", "anon_id": "S01", "rating": "High"}).status_code, 400)
        self.assertEqual(self.client.post("/api/evaluation/observe", headers=FETCH,
                                          json={"observer": "O1", "anon_id": "S99", "rating": "Low"}).status_code, 404)

    def test_demo_lessons_are_never_rated(self):
        self.engine.is_demo = True
        self.engine.start_session()
        self.assertEqual(self.client.get("/api/evaluation/observe/status").get_json(), {"running": False})

    def test_neutral_view_switch(self):
        self.running_lesson()
        self.client.post("/api/evaluation/neutral-view", headers=FETCH, json={"on": True})
        self.assertTrue(self.engine.neutral_boxes)
        self.assertTrue(self.client.get("/api/evaluation/observe/status").get_json()["neutral"])

    def test_pages_and_results(self):
        anon_id = self.running_lesson()
        self.client.post("/api/evaluation/observe", headers=FETCH, json={"observer": "O1", "anon_id": anon_id, "rating": "High"})
        self.assertEqual(self.client.get("/evaluation/observe").status_code, 200)
        self.assertIn('id="observer-study"', self.client.get("/evaluation").data.decode())
        result = self.client.get("/api/evaluation/agreement").get_json()
        self.assertEqual((result["ratings"], result["truth"]), (1, "one observer only (O1)"))
        csv_text = self.client.get("/evaluation/observer_ratings.csv").data.decode()
        self.assertIn(anon_id, csv_text)

    def test_switched_off(self):
        with mock.patch.object(config, "OBSERVER_STUDY", False):
            self.assertEqual(self.client.get("/evaluation/observe").status_code, 404)
            self.assertEqual(self.client.get("/api/evaluation/agreement").status_code, 404)
            self.assertNotIn('id="observer-study"', self.client.get("/evaluation").data.decode())

    def test_only_codes_and_levels_are_stored(self):
        with db.connect() as connection:
            kinds = {c["type"] for c in connection.execute("PRAGMA table_info(observer_ratings)")}
        self.assertLessEqual(kinds, {"INTEGER", "REAL", "TEXT"})


class TestDefaults(unittest.TestCase):
    def test_off_by_default(self):
        with open(os.path.join(config.BASE_DIR, "config.py"), encoding="utf-8") as f:
            self.assertIn("OBSERVER_STUDY = False", f.read())


if __name__ == "__main__":
    unittest.main()
