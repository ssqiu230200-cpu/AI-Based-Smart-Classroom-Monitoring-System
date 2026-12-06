# Version 1.0.1: the dashboard works completely offline - no page loads anything from the internet; the two fonts
# (DM Sans, Noto Sans Arabic) are bundled with their SIL Open Font License; the simulated classroom is only
# switched on by the portable START_SIMULATION.bat (config.py itself keeps DEMO_MODE = False).
# Run from the project folder:  python -m unittest tests.test_offline_assets -v


import os
import re
import tempfile
import unittest
from unittest import mock

import config
from app import app
from core.demo import DemoEngine
from web import db

STATIC = os.path.join(config.BASE_DIR, "web", "static")
EXTERNAL = re.compile(r"""(?:src|href)\s*=\s*["']\s*(?:https?:)?//""", re.I)
CSS_EXTERNAL = re.compile(r"""url\(\s*["']?\s*(?:https?:)?//|@import\s+["']?(?:https?:)?//""", re.I)


class TestNoExternalAssets(unittest.TestCase):
    def test_templates_load_nothing_from_the_internet(self):
        folder = os.path.join(config.BASE_DIR, "web", "templates")
        for name in os.listdir(folder):
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                text = f.read()
            self.assertIsNone(EXTERNAL.search(text), f"{name} loads an external file")
            self.assertNotIn("fonts.googleapis.com", text, name)

    def test_css_and_js_load_nothing_from_the_internet(self):
        for folder, _, files in os.walk(STATIC):
            for name in files:
                if name.endswith((".css", ".js")):
                    with open(os.path.join(folder, name), encoding="utf-8") as f:
                        text = f.read()
                    self.assertIsNone(CSS_EXTERNAL.search(text), name)

    def test_fonts_and_licences_are_bundled(self):
        fonts = os.path.join(STATIC, "fonts")
        for sheet, family, licence in (("fonts.css", "DM Sans", "OFL-DMSans.txt"),
                                       ("fonts_arabic.css", "Noto Sans Arabic", "OFL-NotoSansArabic.txt")):
            with open(os.path.join(fonts, sheet), encoding="utf-8") as f:
                css = f.read()
            self.assertIn(f"font-family: '{family}'", css)
            files = re.findall(r"url\(([^)]+)\)", css)
            self.assertTrue(files)
            for local in files:
                self.assertFalse(local.startswith(("http", "//")), local)
                self.assertTrue(os.path.exists(os.path.join(fonts, local)), local)
            with open(os.path.join(fonts, licence), encoding="utf-8") as f:
                self.assertIn("SIL Open Font License, Version 1.1", f.read())


class TestPagesUseLocalFonts(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()
        app.config.update(ENGINE=DemoEngine(seed=0), TESTING=True)
        self.client = app.test_client()

    def tearDown(self):
        config.DATABASE_PATH = self.saved
        self.folder.cleanup()

    def test_login_and_kurdish_pages(self):
        page = self.client.get("/login").data.decode()
        self.assertIn("/static/fonts/fonts.css", page)
        self.assertNotIn("googleapis", page)
        self.client.post("/language", data={"lang": "ckb"})
        page = self.client.get("/login").data.decode()
        self.assertIn("/static/fonts/fonts_arabic.css", page)
        for path in ("/static/fonts/fonts.css", "/static/fonts/fonts_arabic.css", "/static/fonts/dmsans-0.woff2"):
            self.assertEqual(self.client.get(path).status_code, 200, path)


def config_copy(simulation):
    """config.py evaluated in its own namespace (the loaded config module is never changed)."""
    with open(config.__file__, encoding="utf-8") as f:
        source = f.read()
    values = {"__file__": config.__file__, "__name__": "config_copy"}
    env = dict(os.environ)
    env.pop("SMART_CLASSROOM_SIMULATION", None)
    if simulation:
        env["SMART_CLASSROOM_SIMULATION"] = "1"
    with mock.patch.dict(os.environ, env, clear=True):
        exec(compile(source, config.__file__, "exec"), values)
    return values


class TestSimulationSwitch(unittest.TestCase):
    def test_demo_mode_stays_off_without_the_launcher(self):
        self.assertFalse(config_copy(False)["DEMO_MODE"])
        self.assertFalse(config.DEMO_MODE)

    def test_only_the_simulation_launcher_switches_it_on(self):
        self.assertTrue(config_copy(True)["DEMO_MODE"])


if __name__ == "__main__":
    unittest.main()
