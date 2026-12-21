# ============================================================
# AI Model page, Stage C: the organised page (cards · Playground · 3 tabs · 4 collapsed sections).
# Checks the order, that details are only shown on request, that every number is the verified one, that
# regressions are listed, that ALL full tables still exist (inside "Advanced evaluation"), and all 3 languages.
#   python -m unittest tests.test_model_stage_c
# ============================================================

import json
import os
import re
import tempfile
import unittest

import config
from app import app
from core.demo import DemoEngine
from database import db
from web import model_intelligence as mi
from web import model_page

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class PageTestCase(unittest.TestCase):
    """Signed-in test client on an isolated temporary database (never the real one)."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()
        app.config.update(ENGINE=DemoEngine(seed=0), TESTING=True)
        self.client = app.test_client()
        self.client.post("/login", data={"email": "teacher@smartclassroom.local",
                                         "password": db.first_run_password(db.DEFAULT_ACCOUNTS[0])})

    def tearDown(self):
        config.DATABASE_PATH = self.saved
        self.folder.cleanup()


def visible(page):
    """The page without its <script> blocks (all texts are also sent to the browser as window.I18N)."""
    return re.sub(r"<script(?! type=\"application/json\").*?</script>", "", page, flags=re.S)


class TestStageCLayout(PageTestCase):
    def page(self, lang=None):
        if lang:
            self.client.post("/language", data={"lang": lang, "next": "/model"})
        return self.client.get("/model").data.decode()

    def test_order_cards_playground_tabs_then_four_sections(self):
        page = self.page()
        ids = ['id="model-cards"', 'id="playground"', 'id="model-intelligence"', 'id="sec-how"',
               'id="sec-history"', 'id="sec-datasets"', 'id="sec-advanced"']
        positions = [page.index(i) for i in ids]
        self.assertEqual(positions, sorted(positions))

    def test_four_sections_are_collapsed_by_default(self):
        page = self.page()
        for section in ("sec-how", "sec-history", "sec-datasets", "sec-advanced"):
            tag = re.search(rf'<details[^>]*id="{section}"[^>]*>', page).group(0)
            self.assertNotIn(" open", tag, section)

    def test_one_tab_shown_at_a_time(self):
        page = self.page()
        panels = re.findall(r'<div class="intel-panel" role="tabpanel" id="(panel-\w+)"[^>]*?( hidden)?>', page)
        self.assertEqual([p for p, _ in panels], ["panel-perf", "panel-improve", "panel-class"])
        self.assertEqual([bool(h) for _, h in panels], [False, True, True])
        self.assertEqual(page.count('aria-selected="true"'), 1)

    def test_all_full_tables_are_kept_inside_advanced(self):
        page = self.page()
        advanced = page[page.index('id="sec-advanced"'):]
        for marker in ('id="model-v6b"', 'id="model-upgrade"', 'class="matrix"', "Haar Cascade",
                       "Precision, recall and F1", "Turned and far faces"):
            if marker.startswith("id=") and marker.split('"')[1] in ("model-v6b", "model-upgrade"):
                key = "v6b_upgrade" if "v6b" in marker else "upgrade"
                if not model_page.page_data().get(key):
                    continue
            self.assertIn(marker.lower(), advanced.lower(), marker)
        self.assertIn('id="dataset-table"', page[page.index('id="sec-datasets"'):page.index('id="sec-advanced"')])

    def test_cards_keep_numbers_and_move_details_to_the_tooltip(self):
        page = self.page()
        cards = page[page.index('id="model-cards"'):page.index('id="playground"')]
        card = mi.summary_cards()[1]                                   # FER+ card
        if card["status"] != "not_measured":
            self.assertIn(f'{card["value"]}%</div>', cards)
            foot = re.search(r'data-card="ferplus".*?<div class="kpi-foot">(.*?)</div></div>', cards, re.S).group(1)
            self.assertNotIn("macro-F1", foot)                        # secondary metric: tooltip only
            title = re.search(r'data-card="ferplus"[^>]*title="([^"]*)"', cards).group(1)
            self.assertIn(str(card["macro_f1"]), title)
            self.assertIn(card["date"], title)
            if card.get("overlap"):
                self.assertIn(f'{card["overlap"]["accuracy"]}%', foot)  # short "overlaps removed" tag stays visible

    def test_every_value_filled_in_all_three_languages(self):
        for lang in ("en", "ckb", "ms"):
            page = visible(self.page(lang))
            self.assertIsNone(re.search(r"\{[a-z_]+\}", page), lang)
            self.assertNotIn("Missing translation", page)
        self.assertIn('dir="rtl"', self.page("ckb"))
        self.page("en")


class TestStageCNumbers(unittest.TestCase):
    def test_emotion_performance_is_the_verified_file(self):
        perf = mi.emotion_performance()
        path = os.path.join(config.BASE_DIR, mi.OVERLAP_FILE)
        if perf["status"] != "measured" or not os.path.exists(path):
            self.skipTest("overlap results not on this computer")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        for test, (orig, removed) in mi.OVERLAP_SETS.items():
            for split, name in (("original", orig), ("removed", removed)):
                got = {e["emotion"]: e for e in perf["sets"][test][split]["emotions"]}
                for emotion, row in data[name]["per_class"].items():
                    self.assertEqual(got[emotion]["f1"], row["f1"])
                    self.assertEqual(got[emotion]["precision"], row["precision"])
                    self.assertEqual(got[emotion]["recall"], row["recall"])
                    self.assertEqual(got[emotion]["count"], row["support"])

    def test_main_confusions_come_from_the_confusion_row(self):
        row = [5, 0, 1, 0, 30, 4, 0]                          # true "angry": 30 read as neutral, 4 as sad
        out = mi._confusions(row, 0)
        self.assertEqual([c["emotion"] for c in out], ["neutral", "sad"])
        self.assertEqual(out[0]["pct"], 75.0)

    def test_one_limitation_chosen_only_from_numbers(self):
        base = {"precision": 80.0, "recall": 80.0, "f1": 80.0, "count": 500,
                "confusions": [{"emotion": "neutral", "count": 1, "pct": 1.0}]}
        self.assertEqual(mi._limitation({**base, "count": 67})["key"], "lim_few_faces")
        self.assertEqual(mi._limitation({**base, "recall": 43.5})["key"], "lim_missed")
        self.assertEqual(mi._limitation({**base, "precision": 60.0})["key"], "lim_over_said")
        self.assertEqual(mi._limitation({**base, "f1": 60.0})["key"], "lim_mixed_up")
        self.assertEqual(mi._limitation(base)["key"], "lim_strong_test_only")

    def test_regressions_are_listed_never_hidden(self):
        steps = mi.improvement_steps(model_page.page_data())
        for step in steps:
            every = step["improved"] + step["regressed"] + step["same"]
            for item in every:
                worse = item["new"] < item["old"] if item["better"] == "higher" else item["new"] > item["old"]
                if worse:
                    self.assertIn(item, step["regressed"])
        v6 = model_page.v6b_upgrade()
        if v6:                                           # measured: fear and sad F1 on FER+ went down with v6b
            regressed = {(i["label"], i.get("emotion")) for i in steps[0]["regressed"]}
            for w in v6["weak"]:
                if w["ferplus"][1] < w["ferplus"][0]:
                    self.assertIn(("model.up_ferplus", w["emotion"]), regressed)

    def test_classroom_values_say_which_model_and_when(self):
        room = mi.classroom_performance(model_page.page_data())
        if room["status"] != "measured":
            self.skipTest("no measurements")
        live = mi.deployed()["name"]
        for m in room["measured"]:
            self.assertTrue(m["date"], m["key"])
            self.assertTrue(m["source"].startswith("results/"), m["key"])
            self.assertEqual(m["live_model"], m["model"] == live)
        light = next((m for m in room["measured"] if m["key"] == "cp_light"), None)
        if light:
            self.assertEqual(light["model"], "v3")          # lighting test was v3 alone - never shown as the live model
            self.assertFalse(light["live_model"])
        self.assertEqual(room["last_updated"], max(m["date"] for m in room["measured"]))
        keys = {g["key"] for g in room["guidance"]}
        self.assertFalse(keys & {m["key"] for m in room["measured"]})   # guidance kept apart from measurements


if __name__ == "__main__":
    unittest.main()
