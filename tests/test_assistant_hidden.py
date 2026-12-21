# Tests for config.AI_ASSISTANT = False: the AI teaching assistant is not on the screen
#  - Live Monitor: no assistant panel, no F9 / Break taken buttons, no Coach tips, no pop-ups
#  - Alerts and Settings: no assistant advice, no F9 line, no Coach test button
#  - the rest of the dashboard (alerts, "What can I do?" tips, camera, charts) still works
# Run from the project folder:  python -m unittest tests.test_assistant_hidden -v

import os
import re
import tempfile
import unittest

import config
from app import app
from core.demo import DemoEngine
from database import db

TEACHER = {"email": "teacher@smartclassroom.local", "password": "tpass4821", "role": "Teacher"}


def visible(page):
    """The page without window.I18N (all texts of the language are sent in the background, never shown)."""
    return re.sub(r"window\.I18N = .*?;\n", "", page, flags=re.S)


class TestAssistantHidden(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = (config.DATABASE_PATH, config.AI_ASSISTANT)
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        config.AI_ASSISTANT = False
        db.init_db()
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        self.client = app.test_client()
        self.client.post("/login", data=TEACHER)

    def tearDown(self):
        config.DATABASE_PATH, config.AI_ASSISTANT = self.saved
        self.folder.cleanup()

    def test_live_page_without_the_assistant(self):
        page = visible(self.client.get("/live").data.decode())
        self.assertNotIn("window.I18N", page)
        for part in ('id="assistant"', "Class engagement advisor", 'id="coach-ask"', 'id="coach-break"', "Break taken"):
            self.assertNotIn(part, page)
        self.assertIn("const COACH_ENABLED = false;", page)           # no Coach tips, pop-ups or F9
        self.assertIn("const AI_ASSISTANT = false;", page)
        self.assertIn('id="alert-banner"', page)                      # alerts still work
        self.assertIn('id="camera-box"', page)

    def test_alerts_and_settings_without_the_assistant(self):
        alerts = visible(self.client.get("/alerts").data.decode())
        self.assertNotIn('id="insight-list"', alerts)
        self.assertNotIn("Class engagement advisor", alerts)
        self.assertIn('id="what-can-i-do"', alerts)                   # the standard tips stay
        settings = visible(self.client.get("/settings").data.decode())
        self.assertNotIn('id="coach-test"', settings)
        self.assertNotIn("F9", settings)
        self.assertIn('id="sound-test"', settings)                    # the normal alert sound test instead

    def test_switch_on_shows_it_again(self):
        config.AI_ASSISTANT = True
        self.assertIn('id="assistant"', self.client.get("/live").data.decode())


if __name__ == "__main__":
    unittest.main()
