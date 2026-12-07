# Tests for the final design + AI Model page update:
#   - one "Royal Purple & Gold" theme for the Login page and all pages after login, engagement colours unchanged,
#     no glass blur on the dashboard (speed), crystals only re-coloured (purple + gold edge)
#   - Live Monitor: big camera view at the top, full-screen numbers bar
#   - AI Model page: real numbers from results/*.json (v3 + v4b), model history, turned / far faces, pipeline,
#     "Try the model" answered by the live mix
# Run from the project folder:  python -m unittest discover tests -v

import os
import re
import tempfile
import unittest
from unittest import mock

import app as app_module
import config
from app import app
from core.demo import DemoEngine
from web import db, model_page

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FETCH = {"X-Requested-With": "fetch"}


def read(*parts):
    with open(os.path.join(PROJECT, *parts), encoding="utf-8") as f:
        return f.read()


class TestColours(unittest.TestCase):
    def test_one_theme_for_login_and_dashboard(self):
        # Royal Purple & Gold: the Login page and every page after login load the same theme
        self.assertIn("css/theme.css", read("web", "templates", "base.html"))
        self.assertIn("css/theme.css", read("web", "templates", "login.html"))

    def test_glass_blur_only_on_login_card_and_small_popups(self):
        theme = read("web", "static", "css", "theme.css")
        self.assertIn("--glass-blur: none", theme)                    # cards / sidebar / Live Monitor: no blur
        login_card = theme[theme.index(".login-card {"):theme.index("}", theme.index(".login-card {"))]
        self.assertIn("backdrop-filter: blur(", login_card)
        self.assertIn("body:has(#camera-box) .toast", theme)          # no blur on the camera page
        self.assertIn(".aurora span { display: none; }", theme)       # no big moving background blobs

    def test_crystals_purple_with_gold_edge_same_shape(self):
        icons = read("web", "templates", "_icons.html")
        crystal = icons[icons.index("macro crystal"):icons.index("endmacro", icons.index("macro crystal"))]
        for colour in ("#A99BFF", "#7B61FF", "#3A22B0", "#F3C86F"):
            self.assertIn(colour, crystal)
        self.assertNotIn("#5C8DFF", crystal)                                     # no blue left
        self.assertIn('viewBox="0 0 200 260"', crystal)                          # same size / shape
        self.assertEqual(crystal.count("<polygon"), 5)                           # same facets

    def test_new_colours_and_unchanged_engagement_colours(self):
        theme = read("web", "static", "css", "theme.css")
        for colour in ("#0E0A40", "#1A0F5C", "#2D0140", "#7B61FF", "#A99BFF", "#E5A83C", "#F3C86F", "#B8B0E6"):
            self.assertIn(colour, theme)
        self.assertNotIn("#A305A6", theme)                                       # magenta removed
        # High / Medium / Low keep their meaning: the theme never redefines them
        self.assertIsNone(re.search(r"--(high|medium|low)(-soft)?\s*:", theme))
        self.assertIn(":not(.t-high):not(.t-medium):not(.t-low)", theme)            # gold never on a level number


class TestPages(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        self.client = app.test_client()
        self.client.post("/login", data={"email": "teacher@smartclassroom.local",
                                         "password": "tpass4821", "role": "Teacher"})

    def tearDown(self):
        config.DATABASE_PATH = self.saved
        self.folder.cleanup()

    def test_camera_view_is_first_and_full_width(self):
        page = self.client.get("/live").data.decode()
        self.assertIn('class="main-row camera-row"', page)
        self.assertLess(page.index('id="camera-box"'), page.index('class="kpis"'))   # camera above the numbers
        self.assertLess(page.index('class="kpis"'), page.index('id="students-list"'))
        for element in ("fs-stats", "fs-students", "fs-participating", "fs-engagement", "fs-lowshare", "fs-exit"):
            self.assertIn(f'id="{element}"', page)
        # the numbers bar is inside the camera box, so it is visible in full screen
        box = page[page.index('id="camera-box"'):page.index('class="legend"', page.index('id="camera-box"'))]
        self.assertIn('id="fs-stats"', box)

    def test_bigger_view_does_not_change_the_stream(self):
        import core.engine as engine
        self.assertEqual(engine.STREAM_MAX_WIDTH, 960)          # only the browser shows it bigger

    def test_model_page_shows_the_live_mix(self):
        # the visible page only (every page also sends all texts to the browser in a <script>, window.I18N)
        page = re.sub(r"<script.*?</script>", "", self.client.get("/model").data.decode(), flags=re.S)
        self.assertIn(model_page.mix_name(), page)
        self.assertIn("Model development history", page)                     # Stage C: collapsed section title
        self.assertIsNone(re.search(r"\{[a-z_0-9]+\}", page))                   # every {value} was filled in
        data = model_page.page_data()
        if data["headline"]["ferplus"]:
            self.assertIn(f'{data["headline"]["ferplus"]["accuracy"]}%', page)
        self.assertNotIn("last 10 predictions", page)                          # old smoothing text is gone

    def test_try_api_says_which_model_answered(self):
        class Mix:
            _run_v4, partner_key = object(), "v4b"
        with mock.patch.object(app_module, "get_model_classifier", return_value=Mix()), \
                mock.patch.object(app_module, "try_model", return_value=[{"correct": True}]):
            answer = self.client.post("/api/model/try", headers=FETCH).get_json()
        self.assertEqual(answer["model"], "v3 + v4b")


class TestModelNumbers(unittest.TestCase):
    """The page numbers are read from the results files - never typed in by hand."""

    def setUp(self):
        self.data = model_page.page_data()
        if not self.data["headline"]["ferplus"]:
            self.skipTest("results/model_v5/comparison.json not made yet")

    def test_headline_matches_the_results_files(self):
        if model_page.new_mix_live() or model_page.v6b_live():
            self.skipTest("new mix live - tests/test_live_model_set.py checks its headline")
        compare = model_page.load_results("model_v5/comparison.json")
        straight = next(r for r in compare["rows"] if r["angle"] == 0 and r["size"] == 48)
        h = self.data["headline"]
        self.assertEqual(h["ferplus"]["accuracy"], straight["ferplus"]["v3+v4b"]["accuracy"])
        self.assertEqual(h["raf"]["accuracy"], straight["raf"]["v3+v4b"]["accuracy"])
        step_h = model_page.load_results("step_h.json")
        self.assertEqual(h["ece"]["after"]["ece"], step_h["temperature"]["mix"]["after"]["ece"])
        self.assertEqual(h["speed"]["version"], "all upgrades on")

    def test_history_statuses(self):
        rows = {r["key"]: r for r in self.data["history"] if r["key"]}
        old = "previous" if (model_page.new_mix_live() or model_page.v6b_live()) else None   # v3 + v4b = fallback
        self.assertEqual(rows["v3+v4b"]["status"], old or "live")
        self.assertEqual(rows["v3"]["status"], "in_mix")
        self.assertEqual(rows["v4b"]["status"], old or "in_mix")
        self.assertEqual(rows["v4"]["status"], "fallback")
        self.assertEqual(rows["v5"]["status"], "not_used")
        self.assertIn("why", rows["v5"])
        self.assertEqual(rows["v3+v4b+v5"]["status"], "not_used")
        self.assertLess(rows["v3+v4b+v5"]["why_mix"]["accuracy"], 80.0)       # the reason it is not used
        self.assertEqual(sum(r["status"] == "live" for r in self.data["history"]), 1)

    def test_turned_and_far_tables(self):
        tf = self.data["turned_far"]
        self.assertEqual([r["angle"] for r in tf["turned"]], [0, 15, 30, 45])
        self.assertEqual([r["size"] for r in tf["far"]], [20, 28, 36, 48])
        for row in tf["turned"] + tf["far"]:
            self.assertIsNotNone(row["v3"])
            self.assertIsNotNone(row["mix"])

    def test_pipeline_values_come_from_config(self):
        self.assertEqual(self.data["side_yaw"], config.SIDE_FACE_YAW)
        self.assertEqual(self.data["far"]["from"], config.MIN_FACE_SIZE_COUNT)
        self.assertEqual(self.data["far"]["to"], config.MIN_FACE_SIZE_EMOTION - 1)
        if config.SMOOTHING == "ema":
            self.assertEqual(self.data["ema"], config.EMA_SECONDS)

    def test_classifier_name(self):
        class Alone:
            _run_v4 = None
        self.assertEqual(model_page.classifier_name(Alone()), "v3")


if __name__ == "__main__":
    unittest.main()
