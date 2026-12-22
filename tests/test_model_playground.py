# Tests for the Model Playground (AI Model page, Stage B) and the Stage A overlap corrections.
# No TensorFlow needed: a fake classifier stands in for the real one; the real data file is used when present.
# Run from the project folder:  python -m unittest tests.test_model_playground -v

import csv
import json
import os
import random
import re
import tempfile
import unittest
from unittest import mock

import numpy as np

import app as app_module
import config
from app import app
from core.demo import DemoEngine
from core.engagement import EMOTIONS
from tools.models import build_playground_data as builder
from web import model_intelligence as mi, model_playground as pg
from database import db

FETCH = {"X-Requested-With": "fetch"}


def fake_data(per_class=3):
    """A small playground data set in memory: per class `per_class` faces with distinct brightness."""
    n = per_class * len(EMOTIONS)
    labels = np.repeat(np.arange(len(EMOTIONS)), per_class).astype(np.uint8)
    faces = np.stack([np.full((48, 48), 20 + 3 * i, np.uint8) for i in range(n)])
    faces[:, 10:38, 10:38] += 60                                       # some structure for blur / contrast
    votes = np.zeros((n, 7), np.uint8)
    votes[np.arange(n), labels] = 6
    votes[np.arange(n), (labels + 1) % 7] = 4
    return {"faces": faces, "votes": votes, "other_votes": np.zeros(n, np.uint8), "ferplus": labels,
            "fer2013": (labels + 1) % 7 * (np.arange(n) % 2) + labels * (1 - np.arange(n) % 2),
            "row": np.arange(28709, 28709 + n, dtype=np.int32), "exact_copy": np.arange(n) % 5 == 0}


class FakeClassifier:
    """Answers like models/classifier.py: final = bias(0.2 v3 + 0.8 v6b); v3 and v6b both favour the FER+ label of
    bright pictures and 'neutral' for dark ones (so a light change can change the answer)."""
    labels = EMOTIONS
    partner_key = "v6b"
    _run_v5 = None

    def predict(self, frame, boxes):
        from models.classifier import class_bias, v3_weight
        rows_v3, rows_v6 = [], []
        gray = frame[:, :, 0]
        for x, y, w, h in boxes:
            light = gray[y:y + h, x:x + w].mean()
            target = EMOTIONS.index("neutral") if light < 40 else int(light) % 7
            v3 = np.full(7, 0.05)
            v3[target] = 0.70
            v6 = np.full(7, 0.04)
            v6[target if light > 30 else 0] = 0.76
            rows_v3.append(v3 / v3.sum())
            rows_v6.append(v6 / v6.sum())
        self.last_parts = (np.array(rows_v3), np.array(rows_v6))
        w = v3_weight(None)
        return class_bias(w * self.last_parts[0] + (1 - w) * self.last_parts[1], self.labels)


class PlaygroundCase(unittest.TestCase):
    def setUp(self):
        self.patch = mock.patch.object(pg, "_data", fake_data())
        self.patch.start()

    def tearDown(self):
        self.patch.stop()


class TestBuildRule(unittest.TestCase):
    def test_majority_of_seven_classes_and_no_ties(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        fer, plus = os.path.join(folder.name, "fer.csv"), os.path.join(folder.name, "plus.csv")
        pixels = " ".join(["10"] * 2304)
        rows = [("Training", 3, "0,0,0,0,10,0,0,0,0,0"),        # training: never used
                ("PublicTest", 3, "1,7,1,1,0,0,0,0,0,0"),       # happiness majority -> kept (happy)
                ("PrivateTest", 4, "5,0,0,5,0,0,0,0,0,0"),      # neutral 5 = sadness 5 -> tie -> left out
                ("PrivateTest", 0, "2,0,0,0,1,0,0,7,0,0"),      # contempt majority -> left out
                ("PrivateTest", 0, "0,0,0,0,0,0,0,0,2,8"),      # not a face -> left out
                ("PublicTest", 6, "6,0,0,4,0,0,0,0,0,0")]       # neutral 6 of 10 -> kept; FER2013 said neutral
        with open(fer, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["emotion", "pixels", "Usage"])
            for usage, label, _ in rows:
                w.writerow([label, pixels, usage])
        with open(plus, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Usage", "Image name", "neutral", "happiness", "surprise", "sadness", "anger", "disgust", "fear",
                        "contempt", "unknown", "NF"])
            for i, (usage, _, votes) in enumerate(rows):
                w.writerow([usage, f"fer{i:07d}.png", *votes.split(",")])
        out, counts = os.path.join(folder.name, "out.npz"), os.path.join(folder.name, "counts.json")
        with mock.patch.multiple(builder, FER_CSV=fer, PLUS_CSV=plus, OUT=out, COUNTS=counts,
                                 DUPS=os.path.join(folder.name, "none.json")), mock.patch("builtins.print"):
            builder.main()
        with np.load(out) as d:
            self.assertEqual([EMOTIONS[i] for i in d["ferplus"]], ["happy", "neutral"])
            self.assertEqual(list(d["row"]), [1, 5])
        report = json.load(open(counts))
        self.assertEqual(report["left_out"], {"majority_other": 2, "tie": 1, "no_votes": 0})
        self.assertEqual(report["kept"], 2)

    def test_real_counts_file(self):
        path = os.path.join(config.BASE_DIR, "results", "playground_counts.json")
        if not os.path.exists(path):
            self.skipTest("playground data not built on this computer")
        report = json.load(open(path))
        self.assertEqual(sum(report["per_class"].values()), report["kept"])
        self.assertEqual(set(report["per_class"]), set(EMOTIONS))


class TestSampling(PlaygroundCase):
    def test_seven_emotions_one_per_class(self):
        picks = pg.sample("seven")
        self.assertEqual(sorted(EMOTIONS[pg.data()["ferplus"][i]] for i in picks), sorted(EMOTIONS))

    def test_random_mode_and_focus(self):
        self.assertEqual(len(pg.sample("random")), 7)
        picks = pg.sample("random", focus="sad")
        self.assertTrue(all(EMOTIONS[pg.data()["ferplus"][i]] == "sad" for i in picks))
        self.assertEqual(len(picks), 3)                       # only 3 sad faces in the fake data

    def test_truly_random_and_never_by_correctness(self):
        seen = {tuple(pg.sample("random", rng=random.Random(seed))) for seed in range(20)}
        self.assertGreater(len(seen), 15)
        with mock.patch("web.model_intelligence.classify_faces", side_effect=AssertionError("no inference")):
            pg.sample("seven")                                # sampling never looks at predictions


class TestCards(PlaygroundCase):
    def test_real_prediction_marking_and_details(self):
        cards = pg.cards(list(range(21)), FakeClassifier())
        self.assertEqual(len(cards), 21)
        for card in cards:
            self.assertTrue(card["image"].startswith("data:image/png;base64,"))
            self.assertEqual(card["correct"], card["predicted"] == card["label"])
            self.assertAlmostEqual(sum(card["probabilities"].values()), 100, delta=0.5)
            self.assertEqual(len(card["top_two"]), 2)
            self.assertEqual(card["agreement"]["votes"], 6)
            self.assertEqual(card["agreement"]["total"], 10)
            self.assertIn(card["models_agree"], (True, False))
            self.assertEqual(card["v3"]["top"] == card["v6b"]["top"], card["models_agree"])
        self.assertTrue(any(c["fer2013"] != c["label"] for c in cards))
        self.assertTrue(any(c["exact_copy"] for c in cards))
        self.assertTrue(any(not c["correct"] for c in cards))   # real errors can appear

    def test_sentences_only_from_numbers(self):
        item = {"final": [0.34, 0.29, 0.1, 0.1, 0.07, 0.05, 0.05], "top": "angry",
                "parts": {"agree": False, "v3_top": "angry", "partner_top": "disgust"}}
        keys = {s["key"]: s for s in pg.sentences(item, "sad", {"votes": 5, "total": 10})}
        self.assertEqual(set(keys), {"pg_disagree", "pg_close", "pg_low_conf", "pg_differs", "pg_split"})
        self.assertEqual((keys["pg_close"]["pa"], keys["pg_close"]["pb"]), (34, 29))
        self.assertEqual(keys["pg_low_conf"]["t"], round(config.SUPERVISOR_LOW_CONFIDENCE * 100))
        sure = {"final": [0.9, 0.02, 0.02, 0.02, 0.02, 0.01, 0.01], "top": "angry",
                "parts": {"agree": True, "v3_top": "angry", "partner_top": "angry"}}
        self.assertEqual([s["key"] for s in pg.sentences(sure, "angry", {"votes": 9, "total": 10})], ["pg_agree"])
        # both models said angry, the calibrated final answer is neutral: say so (numbers only, no guessing why)
        moved = {"final": [0.30, 0.02, 0.02, 0.02, 0.60, 0.02, 0.02], "top": "neutral",
                 "parts": {"agree": True, "v3_top": "angry", "partner_top": "angry"}}
        keys = {s["key"]: s for s in pg.sentences(moved, "angry", {"votes": 8, "total": 10})}
        self.assertEqual((keys["pg_bias_moved"]["main"], keys["pg_bias_moved"]["label"]), ("angry", "neutral"))
        # every {value} of every sentence is filled in (names with digits like {v3} would stay unfilled)
        from web import i18n
        for s in pg.sentences(moved, "angry", {"votes": 4, "total": 10}) + pg.sentences(item, "sad", {"votes": 5, "total": 10}):
            values = {k: v for k, v in s.items() if k != "key"}
            self.assertNotRegex(str(i18n.t(f"model.{s['key']}", "en", **values)), r"\{\w+\}", s["key"])


class TestStress(PlaygroundCase):
    def test_every_transformation_is_real_and_fixed(self):
        face = pg.data()["faces"][10]
        outs = {k: pg.transform(face, k) for k in pg.TRANSFORMS}
        for k, out in outs.items():
            self.assertEqual((out.shape, out.dtype), ((48, 48), np.uint8), k)
        np.testing.assert_array_equal(outs["original"], face)
        self.assertAlmostEqual(outs["low_light"].mean(), face.mean() * 0.4, delta=1.0)
        self.assertGreater(outs["bright_light"].mean(), face.mean())
        self.assertLess(outs["low_contrast"].std(), face.std() * 0.5)
        self.assertLess(np.abs(np.diff(outs["blur"].astype(int), axis=1)).max(),
                        np.abs(np.diff(face.astype(int), axis=1)).max())
        self.assertFalse(np.array_equal(outs["low_resolution"], face))
        np.testing.assert_array_equal(pg.transform(face, "blur"), outs["blur"])     # fixed: same every time
        with self.assertRaises(ValueError):
            pg.transform(face, "rotate_head")                                       # no fake head turn

    def test_stress_result_and_sentence(self):
        result = pg.stress(15, "low_light", FakeClassifier())                      # bright face made dark
        self.assertTrue(result["expression_changed"])
        self.assertEqual(result["sentence"]["key"], "st_changed")
        self.assertTrue(result["original"]["image"].startswith("data:image/png"))
        same = pg.stress(15, "original", FakeClassifier())
        self.assertFalse(same["expression_changed"])
        self.assertEqual((same["confidence_change"], same["sentence"]["key"]), (0, "st_stable"))


class RunningEngine(DemoEngine):
    """Looks like a REAL lesson in progress (running, not the demo); no thread is started."""
    is_demo = False

    def __init__(self):
        super().__init__(seed=0)
        self.running = True

    def stop(self):
        self.running = False


class TestPlaygroundApi(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")         # isolated test database
        db.init_db()
        app.config.update(ENGINE=DemoEngine(seed=0), TESTING=True)
        self.client = app.test_client()
        self.client.post("/login", data={"email": "teacher@smartclassroom.local",
                                         "password": db.first_run_password(db.DEFAULT_ACCOUNTS[0])})
        self.patches = [mock.patch.object(pg, "_data", fake_data()),
                        mock.patch.object(app_module, "get_model_classifier", return_value=FakeClassifier())]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        config.DATABASE_PATH = self.saved
        self.folder.cleanup()

    def sample(self, **body):
        return self.client.post("/api/model/playground/sample", json=body, headers=FETCH)

    def test_seven_cards_from_the_real_route(self):
        answer = self.sample(mode="seven")
        self.assertEqual(answer.status_code, 200)
        cards = answer.get_json()["cards"]
        self.assertEqual(len(cards), 7)
        self.assertEqual(sorted(c["label"] for c in cards), sorted(EMOTIONS))
        focus = self.sample(mode="random", focus="fear").get_json()["cards"]
        self.assertTrue(all(c["label"] == "fear" for c in focus))

    def test_stress_route_and_validation(self):
        ok = self.client.post("/api/model/playground/stress", json={"id": 3, "kind": "blur"}, headers=FETCH)
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.get_json()["result"]["kind"], "blur")
        for body in ({"id": 3, "kind": "rotate"}, {"id": 99999, "kind": "blur"}, {"id": "x", "kind": "blur"}):
            self.assertEqual(self.client.post("/api/model/playground/stress", json=body, headers=FETCH).status_code, 400)

    def test_one_request_at_a_time(self):
        with pg.busy:
            self.assertEqual(self.sample(mode="seven").status_code, 429)

    def test_paused_during_a_lesson(self):
        app.config["ENGINE"] = RunningEngine()
        answer = self.sample(mode="seven")
        self.assertEqual(answer.status_code, 409)
        self.assertTrue(answer.get_json()["paused"])
        page = re.sub(r"<script.*?</script>", "", self.client.get("/model").data.decode(), flags=re.S)
        self.assertIn('data-paused="1"', page)

    def test_missing_data_and_missing_model(self):
        with mock.patch.object(pg, "_data", None), mock.patch.object(pg, "DATA_FILE", os.path.join(self.folder.name, "no.npz")):
            answer = self.sample(mode="seven")
        self.assertEqual(answer.status_code, 503)
        self.assertTrue(answer.get_json()["missing_data"])
        with mock.patch.object(app_module, "get_model_classifier", side_effect=OSError("model file missing")):
            answer = self.sample(mode="seven")
        self.assertEqual(answer.status_code, 500)
        self.assertIn("model file missing", answer.get_json()["message"])

    def test_needs_login_and_page_runs_nothing(self):
        self.assertIn(app.test_client().post("/api/model/playground/sample", json={}, headers=FETCH).status_code, (302, 401))
        with mock.patch("web.model_intelligence.classify_faces", side_effect=AssertionError("ran on page open")):
            page = self.client.get("/model").data.decode()
        visible = re.sub(r"<script.*?</script>", "", page, flags=re.S)
        self.assertIn('id="playground"', visible)
        self.assertNotIn("data:image", visible)                                   # no face before the user asks
        self.assertLess(visible.index('id="model-cards"'), visible.index('id="playground"'))

    def test_nothing_written_to_disk(self):
        before = {os.path.join(r, f) for r, _, fs in os.walk(config.BASE_DIR) if "__pycache__" not in r for f in fs}
        self.sample(mode="random")
        self.client.post("/api/model/playground/stress", json={"id": 1, "kind": "low_resolution"}, headers=FETCH)
        after = {os.path.join(r, f) for r, _, fs in os.walk(config.BASE_DIR) if "__pycache__" not in r for f in fs}
        self.assertEqual(sorted(after - before), [])

    def test_three_languages(self):
        for lang in ("en", "ckb", "ms"):
            self.client.post("/language", data={"lang": lang})
            page = self.client.get("/model").data.decode()
            visible = re.sub(r"<script.*?</script>", "", page, flags=re.S)
            self.assertEqual('dir="rtl"' in page, lang == "ckb")
            self.assertNotIn("model.pg_", visible)
            self.assertNotIn("model.st_", visible)
        self.client.post("/language", data={"lang": "en"})


class TestOverlapCorrection(unittest.TestCase):
    def setUp(self):
        if not os.path.exists(os.path.join(config.BASE_DIR, mi.OVERLAP_FILE)):
            self.skipTest("results/overlap/frozen_eval_dedup.json not on this computer")

    def test_both_sets_unchanged_and_labelled(self):
        o = mi.overlap()
        self.assertEqual((o["ferplus"]["original"]["accuracy"], o["ferplus"]["original"]["macro_f1"],
                          o["ferplus"]["original"]["count"]), (80.8, 70.5, 7016))
        self.assertEqual((o["ferplus"]["removed"]["accuracy"], o["ferplus"]["removed"]["macro_f1"],
                          o["ferplus"]["removed"]["count"]), (80.6, 67.5, 6269))
        self.assertEqual((o["ferplus"]["exact_removed"]["accuracy"], o["ferplus"]["exact_removed"]["macro_f1"],
                          o["ferplus"]["exact_removed"]["count"]), (80.5, 68.5, 6459))
        self.assertEqual((o["raf"]["removed"]["accuracy"], o["raf"]["removed"]["count"]), (74.8, 3028))
        self.assertEqual((o["ferplus"]["original"]["ece"], o["ferplus"]["exact_removed"]["ece"],
                          o["ferplus"]["removed"]["ece"]), (4.42, 4.06, 4.1))
        self.assertEqual((o["raf"]["original"]["ece"], o["raf"]["removed"]["ece"]), (2.92, 3.03))
        self.assertTrue(o["matches_deployed_model"])

    def test_cards_show_both_and_no_overlap_not_checked(self):
        cards = {c["key"]: c for c in mi.summary_cards()}
        self.assertEqual(cards["ferplus"]["overlap"]["accuracy"], 80.6)
        self.assertEqual(cards["ferplus"]["overlap"]["count"], 6269)
        self.assertEqual(cards["raf"]["overlap"]["accuracy"], 74.8)
        self.assertTrue(cards["ferplus"]["overlap_checked"])
        self.assertNotIn("overlap_not_checked", [l["key"] for l in mi.limitations()])


if __name__ == "__main__":
    unittest.main()
