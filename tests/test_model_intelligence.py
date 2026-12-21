# Tests for the Model Intelligence Service (web/model_intelligence.py) and the 5 summary cards of the AI Model page
# (Stage A, Dec 2026). No TensorFlow needed: the page must never run the model when it opens.
# Run from the project folder:  python -m unittest tests.test_model_intelligence -v

import hashlib
import os
import re
import tempfile
import unittest
from unittest import mock

import numpy as np

import config
from app import app
from core.demo import DemoEngine
from core.engagement import EMOTIONS
from web import model_intelligence as mi, model_page
from database import db

LIVE_FILE = "model_v6b/comparison.json"
BASELINE_SUMS = os.path.join(os.path.dirname(config.BASE_DIR), "SmartClassroomProject_backups",
                             "phase1_baseline_20261201_213208", "SHA256SUMS.txt")


def candidate(name):
    result = model_page.load_results(LIVE_FILE) or {}
    return next((c for c in result.get("candidates", []) if c["name"] == name), None)


class TestDeployed(unittest.TestCase):
    def test_deployed_is_what_config_loads(self):
        d = mi.deployed()
        self.assertEqual(d["set"], config.LIVE_MODEL_SET)
        self.assertEqual(d["files"][0]["file"], os.path.basename(config.MODEL_PATH))
        self.assertEqual(d["files"][1]["file"], os.path.basename(config.V4_MODEL_PATH))
        self.assertEqual(d["class_bias"], dict(config.CLASS_BIAS))
        if config.LIVE_MODEL_SET == "v3+v6b_tuned":
            self.assertEqual(d["name"], "v3 + v6b")
            self.assertEqual(d["fallback"]["set"], "v3+v6arch_tuned")
            self.assertEqual(d["bias_variant"], "retuned" if config.V6B_BIAS_RETUNED else "first")

    def test_v3_alone(self):
        with mock.patch.object(config, "MODEL_MODE", "v3"):
            self.assertEqual(mi.deployed_key(), ("v3", None))
            self.assertEqual(mi.deployed()["name"], "v3")
            self.assertIsNone(mi.deployed()["fallback"])


class TestVerifiedNumbers(unittest.TestCase):
    def setUp(self):
        if mi.deployed_key() != ("v3+v6b_tuned", "first") or candidate("v3 + v6b tuned") is None:
            self.skipTest("checks the v3 + v6b first-tuning numbers (results/model_v6b/comparison.json)")
        self.cards = {c["key"]: c for c in mi.summary_cards()}

    def test_cards_match_the_results_file_and_chapter4(self):
        tests = candidate("v3 + v6b tuned")["tests"]
        for key, test, chapter4 in (("ferplus", "FER+ test", (80.8, 70.5)), ("raf", "RAF-DB test", (74.6, 66.5)),
                                    ("side", "KDEF 90 deg", (55.1, 52.1))):
            card = self.cards[key]
            self.assertEqual((card["value"], card["macro_f1"]), (tests[test]["accuracy"], tests[test]["macro_f1"]))
            self.assertEqual((card["value"], card["macro_f1"]), chapter4)             # historical numbers unchanged
            self.assertEqual(card["count"], int(np.sum(tests[test]["confusion"])))
            self.assertEqual(card["status"], "current_model")
            # the main value is the ORIGINAL split; FER+ / RAF-DB also carry the overlap-removed set (results/overlap/)
            checked = key != "side" and os.path.exists(os.path.join(config.BASE_DIR, mi.OVERLAP_FILE))
            self.assertEqual((card["filtering"], card["overlap_checked"]), ("original", checked))
            self.assertTrue(card["date"] and card["source"].endswith(LIVE_FILE))
        self.assertEqual(self.cards["ferplus"]["count"], 7016)
        self.assertEqual(self.cards["raf"]["count"], 3068)
        self.assertEqual(self.cards["side"]["previous"]["accuracy"], 26.9)            # v3 + v6-arch, same test
        self.assertEqual(self.cards["side"]["previous"]["status"], "historical_benchmark")

    def test_per_emotion_matches_chapter4(self):
        rows = {r["emotion"]: r for r in mi.result("ferplus")["per_emotion"]}
        self.assertEqual([r["emotion"] for r in mi.result("ferplus")["per_emotion"]], EMOTIONS)
        self.assertEqual((rows["sad"]["precision"], rows["sad"]["recall"], rows["sad"]["f1"]), (74.5, 43.5, 54.9))
        self.assertEqual((rows["disgust"]["f1"], rows["disgust"]["count"]), (51.0, 67))

    def test_retuned_bias_uses_its_own_numbers(self):
        with mock.patch.object(config, "V6B_BIAS_RETUNED", True):
            fer, raf = mi.result("ferplus"), mi.result("raf")
        self.assertEqual((fer["accuracy"], fer["macro_f1"]), (80.8, 70.6))
        self.assertEqual(raf["accuracy"], 74.1)
        self.assertEqual(fer["candidate"], "v3 + v6b retuned (live)")

    def test_speed_is_the_last_measured_run(self):
        speed = self.cards["speed"]
        runs = [model_page.load_results(f)["faces"]["25"]["fps"]["mean"] for f in mi.RUNTIME_FILES
                if model_page.load_results(f)]
        if not runs:
            self.skipTest("no Phase 1 speed files")
        self.assertEqual(speed["status"], "last_runtime")
        self.assertEqual(speed["value"], round(sum(runs) / len(runs), 1))
        self.assertEqual(speed["benchmark"]["fps"], 6.1)                               # 22 Nov benchmark kept
        with mock.patch.object(config, "LIVE_MODEL_SET", "v3+v4b"):                    # another model loaded
            self.assertEqual(mi.runtime_speed()["last"]["status"], "historical")


class TestNotMeasured(unittest.TestCase):
    def test_missing_files_say_not_measured_with_a_reason(self):
        with mock.patch.object(model_page, "load_results", return_value=None):
            cards = {c["key"]: c for c in mi.summary_cards()}
        for key in ("ferplus", "raf", "side", "speed"):
            self.assertEqual(cards[key]["status"], "not_measured")
            self.assertTrue(cards[key]["reason"])
            self.assertNotIn("value", cards[key])                                       # never an invented value
        self.assertEqual(cards["deployed"]["status"], "current_model")

    def test_unknown_set_has_no_numbers(self):
        r = mi.result("ferplus", "v3", None)
        self.assertEqual((r["status"], r["reason"]), ("not_measured", "no_result_file"))


class FakeClassifier:
    """Two-model answer like models/classifier.py: last_parts = (v3, partner); final = bias(0.2 v3 + 0.8 partner)."""
    labels = EMOTIONS
    partner_key = "v6b"
    _run_v5 = None

    def __init__(self, consistent=True):
        self.consistent = consistent

    def predict(self, frame, boxes):
        from models.classifier import class_bias, v3_weight
        n = len(boxes)
        v3 = np.tile(np.eye(7)[EMOTIONS.index("sad")] * 0.6 + 0.4 / 7, (n, 1))
        partner = np.tile(np.eye(7)[EMOTIONS.index("angry")] * 0.6 + 0.4 / 7, (n, 1))
        self.last_parts = (v3, partner)
        final = class_bias(v3_weight(None) * v3 + (1 - v3_weight(None)) * partner, self.labels)
        return final if self.consistent else np.roll(final, 1, axis=1)


class TestPerImage(unittest.TestCase):
    def test_parts_and_agreement(self):
        out = mi.classify_faces([np.full((48, 48), 100, np.uint8)] * 3, FakeClassifier())
        self.assertEqual(len(out), 3)
        for item in out:
            self.assertAlmostEqual(sum(item["final"]), 1.0, places=5)
            self.assertEqual((item["parts"]["v3_top"], item["parts"]["partner_top"]), ("sad", "angry"))
            self.assertFalse(item["parts"]["agree"])
            self.assertEqual(item["parts"]["partner_name"], "v6b")

    def test_parts_from_another_batch_are_not_reported(self):
        out = mi.classify_faces([np.full((48, 48), 100, np.uint8)] * 2, FakeClassifier(consistent=False))
        self.assertTrue(all(item["parts"] is None for item in out))

    def test_no_faces(self):
        self.assertEqual(mi.classify_faces([], FakeClassifier()), [])


class TestPage(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")         # isolated test database
        db.init_db()
        app.config.update(ENGINE=DemoEngine(seed=0), TESTING=True)
        self.client = app.test_client()
        self.client.post("/login", data={"email": "admin@smartclassroom.local", "password": "apass4821"})

    def tearDown(self):
        config.DATABASE_PATH = self.saved
        self.folder.cleanup()

    def get(self, url="/model"):
        """The page without its <script> blocks (they hold the whole translation dictionary)."""
        return re.sub(r"<script.*?</script>", "", self.client.get(url).data.decode(), flags=re.S)

    def cards_html(self, page):
        return page[page.index('id="model-cards"'):page.index("</section>", page.index('id="model-cards"'))]

    def test_opening_the_page_never_runs_the_model(self):
        with mock.patch.object(model_page, "get_classifier", side_effect=AssertionError("model loaded")), \
                mock.patch("models.classifier.EmotionClassifier", side_effect=AssertionError("model loaded")):
            page = self.client.get("/model")
        self.assertEqual(page.status_code, 200)
        self.assertNotIn("data:image", page.data.decode())                            # no face picture on open

    def test_cards_show_status_and_no_dash(self):
        cards = self.cards_html(self.get())
        self.assertEqual(cards.count('class="card kpi"'), 5)
        self.assertNotIn("–", cards)
        self.assertEqual(cards.count('class="kpi-status"'), 5)
        self.assertIn(mi.deployed()["name"], cards)

    def test_missing_results_show_not_measured(self):
        with mock.patch.object(model_page, "load_results", return_value=None):
            page = self.get()
        self.assertEqual(self.cards_html(page).count("Not measured"), 4 * 2)            # value + status pill

    def test_only_the_deployed_set_is_called_live(self):
        if not model_page.v6b_live():
            self.skipTest("checks the page while v3 + v6b is live")
        page = self.get()
        section = page[page.index('id="model-upgrade"'):page.index("</section>", page.index('id="model-upgrade"'))]
        self.assertNotIn('class="pill high">', section.split("</thead>")[0])           # v3 + v4b / v6-arch: not LIVE
        self.assertNotIn("All camera upgrades on (live setting)", page)                # measured with v3 + v4b
        self.assertIn("All camera upgrades on (with v3 + v4b)", page)

    def test_three_languages_and_rtl(self):
        for lang, rtl in (("en", False), ("ckb", True), ("ms", False)):
            self.client.post("/language", data={"lang": lang})
            page = self.get()
            self.assertEqual('dir="rtl"' in page, rtl)
            cards = self.cards_html(page)
            self.assertNotIn("model.card_", cards)                                       # every key translated
            self.assertNotIn("model.part_", page)
        self.client.post("/language", data={"lang": "en"})

    def test_teacher_can_open_the_page(self):
        teacher = app.test_client()
        teacher.post("/login", data={"email": "teacher@smartclassroom.local", "password": "tpass4821"})
        self.assertEqual(teacher.get("/model").status_code, 200)


class TestModelFilesUnchanged(unittest.TestCase):
    def test_14_model_checksums(self):
        if not os.path.exists(BASELINE_SUMS) or not os.path.exists(config.MODEL_PATH):
            self.skipTest("baseline checksum list or trained model files not on this computer")
        sums = re.findall(r"([0-9a-f]{64})\s+(\S+\.(?:keras|onnx|caffemodel))", open(BASELINE_SUMS).read())
        self.assertEqual(len(sums), 14)
        for digest, name in sums:
            h = hashlib.sha256()
            with open(os.path.join(config.MODELS_DIR, name), "rb") as f:          # v1.3.0: models\ folder
                for block in iter(lambda: f.read(1 << 20), b""):
                    h.update(block)
            self.assertEqual(h.hexdigest(), digest, name)


if __name__ == "__main__":
    unittest.main()
