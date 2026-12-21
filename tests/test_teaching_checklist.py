# Tests for the final plan Step 9: the last items of the Teaching-mode checklist
#  - Presenting hides the camera / student list (and stops the stream)
#  - Discreet mode (banner, pop-ups, notifications show only the tip)
#  - F9 works on every page
#  - Nothing breaks when the online AI, its package or the internet is missing
# (The other checklist items are tested in test_coach.py, test_classroom_rules.py and test_evaluation.py -
#  see results/chapter4_results.md, section "Teaching mode checks".)
# Run from the project folder:  python -m unittest discover tests -v

import json
import os
import re
import tempfile
import time
import unittest
from unittest import mock

import config
from app import app
from core import ai_assistant
from core.demo import DemoEngine
from core.lesson_summary import make_summary
from database import db
from web.history import SessionSaver
from web.reports import weekly_report

STATIC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")
FETCH = {"X-Requested-With": "fetch"}


def read(*parts):
    with open(os.path.join(STATIC, *parts), encoding="utf-8") as f:
        return f.read()


class TestPresenting(unittest.TestCase):
    """Presenting is drawn in the browser, so the CSS and JavaScript rules are checked here
    (and it was checked by eye in Edge - screenshots in Step 7)."""

    def test_css_hides_camera_list_cards_charts_and_assistant(self):
        css = read("css", "common.css")
        rule = re.search(r"((?:body\.presenting [.\w-]+,?\s*)+)\{\s*display:\s*none", css)
        self.assertIsNotNone(rule)
        hidden = set(re.findall(r"body\.presenting (\.[\w-]+)", rule.group(1)))
        self.assertEqual(hidden, {".kpis", ".main-row", ".charts-row", ".assistant"})

    def test_no_camera_stream_while_presenting(self):
        js = read("js", "live_monitor.js")
        self.assertIn("!streaming && !presenting", js)            # never opens the stream
        self.assertIn("|| presenting) && streaming", js)          # closes an open stream
        self.assertIn('classList.toggle("presenting", on)', js)

    def test_panel_shows_monitoring_and_the_tip(self):
        js = read("js", "live_monitor.js")
        self.assertIn('T("live.monitoring_is_running")', js)           # "Monitoring is running" (translated)
        self.assertIn('$("presenting-tip").textContent', js)


class TestDiscreet(unittest.TestCase):
    def test_on_by_default(self):
        self.assertTrue(config.DISCREET_MESSAGES)
        self.assertTrue(db.DEFAULT_SETTINGS["discreet"])
        self.assertTrue(DemoEngine(seed=0).snapshot()["settings"]["discreet"])

    def test_banner_shows_only_the_tip(self):
        js = read("js", "live_monitor.js")
        self.assertIn("const discreet = data.settings.discreet || presenting;", js)
        self.assertIn('$("alert-message").textContent = discreet ? "" : message.headline;', js)   # no %
        self.assertIn('$("coach-why").hidden = discreet', js)                                     # no why with %

    def test_pop_ups_and_windows_notifications_too(self):
        js = read("js", "common.js")
        self.assertIn('toast.querySelector(".toast-title").textContent = discreet ? "" : message.headline;', js)
        self.assertIn('discreet ? `${BRAND} · ${T("common.suggestion")}`', js)   # "Smart Classroom · Suggestion"


class TestF9EveryPage(unittest.TestCase):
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
        app.config["ENGINE"].stop_session()
        config.DATABASE_PATH = self.saved
        self.folder.cleanup()

    def test_shortcut_is_in_the_shared_script_of_every_page(self):
        js = read("js", "common.js")
        self.assertIn('event.key === "F9"', js)
        self.assertIn('fetch("/api/coach/ask"', js)
        for page in ("/live", "/alerts", "/settings", "/evaluation"):
            with mock.patch.object(config, "AI_ASSISTANT", True):         # the assistant can be switched on
                html = self.client.get(page).data.decode()
            self.assertIn("js/common.js", html, page)
            self.assertIn("COACH_ENABLED = true", html, page)

    def test_f9_answers(self):
        app.config["ENGINE"].start_session()
        answer = self.client.post("/api/coach/ask", headers=FETCH).get_json()
        self.assertEqual(answer["message"]["kind"], "on_demand")


class TestWithoutOnlineAI(unittest.TestCase):
    """No package, no key, no internet, an error or a slow answer: the dashboard keeps working
    with the rule-based advisor and the summaries made in code."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = (config.DATABASE_PATH, config.AI_PROVIDER, config.AI_TIMEOUT_SECONDS)
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        config.AI_PROVIDER = "gemini"
        db.init_db()

    def tearDown(self):
        config.DATABASE_PATH, config.AI_PROVIDER, config.AI_TIMEOUT_SECONDS = self.saved
        self.folder.cleanup()

    def ready(self):
        return mock.patch.object(ai_assistant, "provider_status",
                                 return_value={"provider": "gemini", "ready": True})

    def test_no_internet_gives_no_answer_instead_of_an_error(self):
        def offline(system_text, user_text):
            raise ConnectionError("no internet")
        with self.ready(), mock.patch.dict(ai_assistant.ASK, {"gemini": offline}):
            self.assertIsNone(ai_assistant.ask_ai("x", "y"))

    def test_slow_internet_never_holds_up_the_dashboard(self):
        config.AI_TIMEOUT_SECONDS = 0.2
        def slow(system_text, user_text):
            time.sleep(5)
            return "late"
        with self.ready(), mock.patch.dict(ai_assistant.ASK, {"gemini": slow}):
            start = time.perf_counter()
            self.assertIsNone(ai_assistant.ask_ai("x", "y"))
            self.assertLess(time.perf_counter() - start, 2.5)

    def test_missing_package_or_key_is_reported_not_crashing(self):
        with mock.patch.object(ai_assistant, "_module_found", return_value=False):
            status = ai_assistant.provider_status()
        self.assertFalse(status["ready"])
        self.assertIn("not installed", status["reason"])

    def test_whole_lesson_works_offline(self):
        """Start -> live numbers -> Stop -> lesson summary -> weekly report, with the AI failing."""
        def offline(system_text, user_text):
            raise ConnectionError("no internet")
        engine = DemoEngine(seed=2)
        engine.listener = saver = SessionSaver()
        with self.ready(), mock.patch.dict(ai_assistant.ASK, {"gemini": offline}):
            engine.start_session()
            time.sleep(2.5)
            snapshot = engine.snapshot()
            # Stop without starting the background AI thread (it could still use the temporary
            # database when the test ends); the offline AI path is tested by make_summary below
            with mock.patch.object(config, "AI_LESSON_SUMMARY", False):
                engine.stop_session()
            self.assertTrue(snapshot["running"])
            self.assertGreater(snapshot["stats"]["total"], 0)
            summary = make_summary(saver.session_id, db)
        self.assertEqual(summary["source"], "code")                  # summary made in code
        self.assertIsNotNone(db.get_lesson_summary(saver.session_id))
        json.dumps(weekly_report())                                   # report still builds


if __name__ == "__main__":
    unittest.main()
