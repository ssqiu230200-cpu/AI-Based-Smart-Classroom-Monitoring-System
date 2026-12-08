# Model upgrade (2026-11-20): config.LIVE_MODEL_SET chooses the live mix with ONE line.
#   "v3+v6arch_tuned" = v3 + v6-arch, tuned weights 0.2 / 0.0 + per-emotion bias (the student's choice)
#   "v3+v4b"          = the old live mix, exactly as before (fallback)
# Also checks the AI Model page shows the measured numbers of the live mix (results/model_v4c/final_candidates.json).
# Run from the project folder:  python -m unittest tests.test_live_model_set -v

import os
import unittest
from unittest import mock

import config
from web import model_page


def config_with(live_set):
    """config.py run again with another LIVE_MODEL_SET line (the real config module is not changed)."""
    with open(config.__file__, encoding="utf-8") as f:
        source = f.read()
    line = f'LIVE_MODEL_SET = "{config.LIVE_MODEL_SET}"'
    assert source.count(line) == 1
    values = {"__file__": config.__file__, "__name__": "config_copy"}
    exec(compile(source.replace(line, f'LIVE_MODEL_SET = "{live_set}"'), config.__file__, "exec"), values)
    return values


# Trained models are not in the public repository (dataset licences): only the file checks need them
MODELS_PRESENT = os.path.exists(os.path.join(config.MODELS_DIR, config.MODEL_FILES["v3"]))


class TestOneLineSwitch(unittest.TestCase):
    def test_v6b_is_live(self):
        # 2026-11-22: the student chose v3 + v6b tuned; side-face limit 60 deg
        c = config_with("v3+v6b_tuned")
        self.assertEqual(config.LIVE_MODEL_SET, "v3+v6b_tuned")
        self.assertEqual(c["V4_MODEL"], "v6b")
        self.assertTrue(c["ENSEMBLE_TUNED_WEIGHTS"] and c["CLASS_BIAS_CALIBRATION"])
        self.assertEqual((c["TUNED_FRONTAL_WEIGHT_V3"], c["TUNED_SIDE_WEIGHT_V3"]), (0.2, 0.0))
        self.assertEqual(c["CLASS_BIAS"], c["CLASS_BIASES"]["v3+v6b_tuned"])
        self.assertEqual(c["TEMPERATURES"]["v6b"], 0.68)
        self.assertEqual(c["SIDE_FACE_YAW"], 60)
        if MODELS_PRESENT:                                   # model files are not in the public repository
            self.assertTrue(os.path.exists(c["V4_MODEL_PATH"]))

    def test_first_v6b_tuning_is_live_retune_is_off(self):
        # 2026-11-25 (student): back to the FIRST v6b tuning (FER+ 80.8, RAF-DB 74.6); re-tune kept as an OFF option
        self.assertFalse(config.V6B_BIAS_RETUNED)
        self.assertEqual(config.CLASS_BIAS, {"angry": -0.9, "disgust": -0.4, "fear": -1.2, "happy": 0.0,
                                             "neutral": 0.4, "sad": -0.5, "surprise": -1.1})
        from web import model_page
        head = model_page.headline()
        self.assertEqual((head["ferplus"]["accuracy"], head["raf"]["accuracy"]), (80.8, 74.6))
        with mock.patch.object(config, "V6B_BIAS_RETUNED", True):
            self.assertEqual(model_page.headline()["raf"]["accuracy"], 74.1)

    def test_v6arch_fallback_is_one_line(self):
        c = config_with("v3+v6arch_tuned")
        self.assertEqual(c["SIDE_FACE_YAW"], 45)

    def test_new_mix_settings(self):
        c = config_with("v3+v6arch_tuned")
        self.assertEqual(c["V4_MODEL"], "v6arch")
        self.assertTrue(c["ENSEMBLE_TUNED_WEIGHTS"] and c["CLASS_BIAS_CALIBRATION"])
        self.assertEqual((c["TUNED_FRONTAL_WEIGHT_V3"], c["TUNED_SIDE_WEIGHT_V3"]), (0.2, 0.0))
        self.assertEqual(c["CLASS_BIAS"], {"angry": 0.0, "disgust": -0.7, "fear": -1.0, "happy": 0.0,
                                           "neutral": 0.7, "sad": 0.0, "surprise": -1.4})
        self.assertEqual(c["TEMPERATURES"]["v6arch"], 0.70)
        if MODELS_PRESENT:                                   # model files are not in the public repository
            self.assertTrue(os.path.exists(c["V4_MODEL_PATH"]))

    def test_fallback_is_exactly_the_old_mix(self):
        c = config_with("v3+v4b")
        self.assertEqual(c["V4_MODEL"], "v4b")
        self.assertFalse(c["ENSEMBLE_TUNED_WEIGHTS"] or c["CLASS_BIAS_CALIBRATION"])
        self.assertEqual((c["ENSEMBLE_FRONTAL_WEIGHT_V3"], c["ENSEMBLE_SIDE_WEIGHT_V3"]), (0.3, 0.1))
        self.assertEqual(c["V5_MIX_WEIGHT"], 0.0)

    def test_unknown_set_is_refused(self):
        with self.assertRaises(ValueError):
            config_with("v3+v5")

    @unittest.skipUnless(MODELS_PRESENT, "trained model files are not in the public repository (see README)")
    def test_every_old_model_file_is_kept(self):
        for name in ("v3", "v4", "v4b", "v4c", "v6arch", "v6b"):
            self.assertTrue(os.path.exists(os.path.join(config.MODELS_DIR, config.MODEL_FILES[name])), name)


class TestModelPage(unittest.TestCase):
    def setUp(self):
        self.result = model_page.load_results(model_page.UPGRADE_FILE)
        if not self.result:
            self.skipTest("results/model_v4c/final_candidates.json not made yet")
        self.by_name = {c["name"]: c for c in self.result["candidates"]}

    @mock.patch.object(config, "LIVE_MODEL_SET", "v3+v6arch_tuned")
    def test_new_mix_headline_and_history(self):
        new = self.by_name[model_page.NEW_MIX]
        h = model_page.headline()
        self.assertTrue(h["new_mix"])
        self.assertEqual(h["ferplus"]["accuracy"], new["tests"]["FER+ straight 48 px"]["accuracy"])
        self.assertGreaterEqual(h["ferplus"]["accuracy"], 80.0)                    # the student's 80% rule
        self.assertEqual(h["raf"]["macro_f1"], new["tests"]["RAF-DB straight 48 px"]["macro_f1"])
        self.assertEqual(h["speed"]["fps"], new["live_engine_25_faces"]["fps"]["mean"])
        rows = {r["key"]: r for r in model_page.page_data()["history"] if r["key"]}
        self.assertEqual(rows["v3+v6arch"]["status"], "live")
        self.assertEqual(rows["v6arch"]["status"], "in_mix")
        self.assertEqual(rows["v3+v4b"]["status"], "previous")
        self.assertEqual(rows["v4c"]["status"], "not_used")
        self.assertLess(rows["v4c"]["why_rule"], 80.0)
        self.assertEqual(model_page.mix_name(), "v3 + v6-arch")

    @mock.patch.object(config, "LIVE_MODEL_SET", "v3+v4b")
    def test_fallback_page_is_as_before(self):
        h = model_page.headline()
        self.assertFalse(h["new_mix"])
        rows = {r["key"]: r for r in model_page.page_data()["history"] if r["key"]}
        self.assertEqual(rows["v3+v4b"]["status"], "live")
        self.assertEqual(rows["v3+v6arch"]["status"], "not_used")
        self.assertEqual(sum(r["status"] == "live" for r in model_page.page_data()["history"]), 1)
        self.assertEqual(model_page.mix_name(), "v3 + v4b")

    @mock.patch.object(config, "LIVE_MODEL_SET", "v3+v6b_tuned")
    def test_v6b_headline_history_and_login(self):
        # 2026-11-23: v3 + v6b is live - numbers from results/model_v6b/comparison.json; v6-arch rows "previous"
        old, new = model_page.v6b_candidates()
        if not new:
            self.skipTest("results/model_v6b/comparison.json not made yet")
        h = model_page.headline()
        self.assertEqual(h["ferplus"]["accuracy"], new["tests"]["FER+ test"]["accuracy"])
        self.assertGreaterEqual(h["ferplus"]["accuracy"], 80.0)                   # the student's 80% rule
        self.assertEqual(h["side"]["new"]["macro_f1"], new["tests"]["KDEF 90 deg"]["macro_f1"])
        rows = {r["key"]: r for r in model_page.page_data()["history"] if r["key"]}
        self.assertEqual(rows["v3+v6b"]["status"], "live")
        self.assertEqual(rows["v6b"]["status"], "in_mix")
        self.assertEqual(rows["v3+v6arch"]["status"], "previous")
        self.assertEqual(sum(r["status"] == "live" for r in model_page.page_data()["history"]), 1)
        self.assertEqual(model_page.mix_name(), "v3 + v6b")
        facts = model_page.login_facts()
        self.assertEqual(facts["ferplus"], h["ferplus"]["accuracy"])
        if facts["totals"]:
            self.assertEqual(facts["totals"]["distinct"], 35887 + 15339 + 4898)   # FER+ not counted twice

    def test_upgrade_table_is_read_from_the_file(self):
        up = model_page.upgrade()
        old, new = self.by_name[model_page.OLD_MIX], self.by_name[model_page.NEW_MIX]
        rows = {r["key"]: r for r in up["rows"]}
        self.assertEqual(rows["raf"]["old"]["macro_f1"], old["tests"]["RAF-DB straight 48 px"]["macro_f1"])
        self.assertEqual(rows["kdef45"]["new"]["accuracy"], new["tests"]["KDEF 45 deg"]["accuracy"])
        fear = next(w for w in up["weak"] if w["emotion"] == "fear")
        self.assertEqual(fear["raf"], (old["tests"]["RAF-DB straight 48 px"]["per_emotion_f1"]["fear"],
                                       new["tests"]["RAF-DB straight 48 px"]["per_emotion_f1"]["fear"]))
        self.assertEqual(up["ms"], (old["ms_per_face"], new["ms_per_face"]))


if __name__ == "__main__":
    unittest.main()
