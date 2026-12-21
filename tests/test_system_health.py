# System Health page (Dec 2026 improvement) - regression tests, on an isolated test database.
#  - green / yellow / red: the existing status() rules are unchanged; all_issues() lists every problem with the
#    same limits (its first entry is always status()); several warnings at once
#  - diagnostics: one central source (web/diagnostics.py), every entry complete in en / ckb / ms, possible causes
#    are never stated as facts, no action stops a running lesson
#  - no lesson: "waiting" states, last lesson with only measured numbers ("Not available" otherwise)
#  - stale numbers: a camera loop that stopped sending results is reported, not shown as live
#  - refresh every 5 s, LAN switch unchanged, three languages, Kurdish right-to-left, admin only
# Run from the project folder:  python -m unittest tests.test_system_health -v

import os
import random
import re
import tempfile
import time
import unittest
from unittest import mock

import config
from app import app
from core.demo import DemoEngine
from web import diagnostics, health, i18n
from database import db
from web.history import SessionSaver

FETCH = {"X-Requested-With": "fetch"}
ADMIN = {"email": "admin@smartclassroom.local", "password": "apass4821"}
TEACHER = {"email": "teacher@smartclassroom.local", "password": "tpass4821"}
NOW = 1_800_000_000.0


def numbers(**changes):
    """A /api/health answer of a healthy running lesson; change single values per test."""
    n = {"cpu_pct": 30.0, "ram_used_pct": 50.0, "lesson_running": True, "camera_connected": True,
         "processing_fps": 7.0, "delay_ms": 200, "supervisor": {"last_10_min": {"warnings": []}},
         "last_backup": NOW - 3600}
    n.update(changes)
    return n


class TestStatusRules(unittest.TestCase):
    def test_green_yellow_red(self):
        self.assertEqual(health.status(numbers(), NOW), ("green", "reason_ok"))
        self.assertEqual(health.status(numbers(lesson_running=False, processing_fps=None), NOW), ("green", "reason_ready"))
        self.assertEqual(health.status(numbers(cpu_pct=85), NOW), ("yellow", "reason_cpu_busy"))
        self.assertEqual(health.status(numbers(cpu_pct=97), NOW), ("red", "reason_cpu_full"))
        self.assertEqual(health.status(numbers(camera_connected=False), NOW), ("red", "reason_camera"))
        self.assertEqual(health.all_issues(numbers(), NOW), ["reason_ok"])

    def test_several_warnings_at_once_worst_first(self):
        n = numbers(cpu_pct=85, ram_used_pct=96, processing_fps=3.0, delay_ms=1500, last_backup=None,
                    supervisor={"last_10_min": {"warnings": ["dark", "side"]}})
        found = health.all_issues(n, NOW)
        self.assertEqual(found, ["reason_ram_full", "reason_cpu_busy", "reason_slow", "reason_late", "warn_dark",
                                 "warn_side", "reason_backup"])
        self.assertEqual(found[0], health.status(n, NOW)[1])              # the banner = the existing status rule
        self.assertNotIn("reason_ram_busy", found)                        # one entry per metric
        keys = [e["key"] for e in diagnostics.issues(found)]
        self.assertEqual(keys[0], "reason_ram_full")                      # red before yellow

    def test_all_issues_always_starts_with_the_existing_status(self):
        rng = random.Random(7)
        for _ in range(3000):
            running = rng.random() < 0.7
            n = numbers(cpu_pct=rng.choice([10, 79.9, 80, 94.9, 95, 100]),
                        ram_used_pct=rng.choice([10, 84.9, 85, 94.9, 95]),
                        lesson_running=running, camera_connected=rng.choice([True, False, None]),
                        processing_fps=rng.choice([None, 0, 1.5, 2, 3.9, 4, 7]), delay_ms=rng.choice([None, 999, 1001]),
                        supervisor=rng.choice([None, {"last_10_min": {"warnings": ["unsure"]}}]),
                        last_backup=rng.choice([None, NOW - 3600, NOW - 8 * 86400]))
            colour, reason = health.status(n, NOW)
            found = health.all_issues(n, NOW)
            self.assertEqual(found[0], reason, n)
            self.assertEqual(diagnostics.DIAGNOSTICS[reason]["severity"], colour, n)    # same severity as before

    def test_card_states_use_the_same_limits(self):
        self.assertEqual(health.card_states(numbers(cpu_pct=80, ram_used_pct=85))["cpu"], "busy")
        self.assertEqual(health.card_states(numbers(cpu_pct=95, ram_used_pct=95))["ram"], "full")
        self.assertEqual(health.card_states(numbers(processing_fps=1.5))["processing"], "very_slow")
        self.assertEqual(health.card_states(numbers(lesson_running=False))["camera"], "waiting")


class TestDiagnostics(unittest.TestCase):
    def test_every_entry_is_complete_in_three_languages(self):
        texts = {lang: i18n.load()[lang] for lang in i18n.LANGUAGES}
        for name, info in diagnostics.DIAGNOSTICS.items():
            self.assertIn(info["severity"], ("red", "yellow", "green"))
            self.assertIsInstance(info["evidence"], bool)
            parts = ("title", "detail") if info["severity"] == "green" else diagnostics.PARTS
            for part in parts:
                key = f"diag.{name}_{part}"
                for lang in i18n.LANGUAGES:
                    self.assertTrue(texts[lang].get(key), f"{lang} {key}")
            self.assertEqual(set(diagnostics.describe(name, "ckb")), set(diagnostics.PARTS))

    def test_every_status_rule_and_supervisor_warning_has_an_entry(self):
        source = open(os.path.join(config.BASE_DIR, "web", "health.py"), encoding="utf-8").read()
        for reason in set(re.findall(r'"(reason_[a-z_]+)"', source)):
            self.assertIn(reason, diagnostics.DIAGNOSTICS)
        from core import model_supervisor
        for warning in [w for _, _, w in model_supervisor.WARNINGS] + ["disagree", "one_emotion"]:
            self.assertIn("warn_" + warning, diagnostics.DIAGNOSTICS)

    def test_possible_causes_are_not_stated_as_facts_and_no_action_stops_a_lesson(self):
        for name, info in diagnostics.DIAGNOSTICS.items():
            if info["severity"] == "green":
                continue
            texts = diagnostics.describe(name, "en")
            if not info["evidence"]:
                self.assertTrue(texts["cause"].startswith("Possible cause"), name)
            action = texts["action"].lower()
            for risky in ("stop the lesson", "restart", "close the dashboard", "stop session"):
                if risky in action:
                    self.assertTrue(action.startswith("after the lesson") or "do not stop" in action, name)


class HealthPageCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "health.db")
        self.addCleanup(self.restore, saved)
        db.init_db()
        self.engine = DemoEngine(seed=0)
        self.saver = SessionSaver()
        self.engine.listener = self.saver
        app.config.update(TESTING=True, ENGINE=self.engine, SAVER=self.saver)
        self.client = app.test_client()
        self.client.post("/login", data=ADMIN)

    def restore(self, saved):
        self.engine.stop_session()
        app.config.pop("SAVER", None)
        config.DATABASE_PATH = saved
        self.folder.cleanup()

    def api(self):
        return self.client.get("/api/health").get_json()


class TestHealthPage(HealthPageCase):
    def test_no_lesson_waiting_and_last_lesson_without_history(self):
        data = self.api()
        self.assertEqual((data["states"]["camera"], data["states"]["processing"]), ("waiting", "waiting"))
        self.assertIsNone(data["last_lesson"])                            # nothing measured yet: nothing invented
        self.assertIsNone(data["live_age_s"])
        self.assertEqual(data["issues"][-1] if data["status"] == "green" else "x", "reason_ready" if data["status"] == "green" else "x")

    def test_last_lesson_shows_only_measured_numbers(self):
        self.engine.is_demo = False                                       # saved like a real lesson (demo ones are hidden)
        self.engine.session_meta = {"teacher_id": db.get_user_by_email(TEACHER["email"])["id"], "class_id": 1}
        self.engine.start_session()
        time.sleep(2.2)
        self.engine.stop_session()
        last = self.api()["last_lesson"]
        self.assertEqual(last["id"], self.saver.session_id)
        self.assertIsNone(last["cpu_pct"])                                # CPU per lesson was never stored
        self.assertGreater(last["fps"], 0)                                # the engine's own last measurement
        app.config["SAVER"] = SessionSaver()                              # e.g. after a restart: not in memory
        last = self.api()["last_lesson"]
        self.assertEqual(last["id"], self.saver.session_id)               # the lesson is still found ...
        self.assertEqual((last["fps"], last["processing_ms"]), (None, None))   # ... but "Not available", not guessed

    def test_running_lesson_is_live_then_stale_when_results_stop(self):
        self.engine.start_session()
        time.sleep(1.5)
        data = self.api()
        self.assertTrue(data["lesson_running"])
        self.assertLess(data["live_age_s"], data["stale_after_s"])
        self.assertEqual(data["stale_after_s"], 2 * config.HEALTH_REFRESH_SECONDS)
        with mock.patch("time.monotonic", return_value=time.monotonic() + 60):
            self.assertGreater(health.live_age(self.engine), data["stale_after_s"])   # the page marks it "Not updating"

    def test_page_refreshes_every_five_seconds_and_keeps_the_lan_switch(self):
        self.assertEqual(config.HEALTH_REFRESH_SECONDS, 5)
        page = self.client.get("/health").get_data(as_text=True)
        self.assertIn('data-refresh="5"', page)
        self.assertIn('id="lan-switch"', page)
        self.assertIn('id="check-again"', page)
        answer = self.client.post("/api/lan", json={"on": True}, headers=FETCH).get_json()
        self.assertTrue(answer["ok"] and answer["on"])
        self.assertTrue(db.get_lan_mode())
        self.client.post("/api/lan", json={"on": False}, headers=FETCH)
        self.assertFalse(db.get_lan_mode())

    def test_admin_only(self):
        teacher = app.test_client()
        teacher.post("/login", data=TEACHER)
        self.assertEqual(teacher.get("/health").status_code, 403)
        self.assertEqual(teacher.get("/api/health").status_code, 403)
        self.assertEqual(teacher.post("/api/lan", json={"on": True}, headers=FETCH).status_code, 403)

    def test_three_languages_and_kurdish_right_to_left(self):
        admin = db.get_user_by_email(ADMIN["email"])
        for lang in ("en", "ckb", "ms"):
            db.set_language(admin["id"], lang)
            page = self.client.get("/health").get_data(as_text=True)
            self.assertIn(str(i18n.t("health.check_again", lang)), page)
            self.assertIn(str(i18n.t("health.view_diagnostics", lang)), page)
            self.assertNotIn("Missing translation", page)
            if lang == "ckb":
                self.assertRegex(page, r'<html[^>]*dir="rtl"')
            else:
                self.assertRegex(page, r'<html[^>]*dir="ltr"')
        db.set_language(admin["id"], "en")

    def test_answer_has_every_field_the_page_uses(self):
        data = self.api()
        for key in ("status", "reason", "issues", "diagnostics", "states", "measured_at", "live_age_s", "stale_after_s",
                    "last_lesson", "cpu_pct", "ram_used_pct", "ram_app_mb", "ram_total_gb", "supervisor", "capture"):
            self.assertIn(key, data)
        self.assertEqual(data["diagnostics"][0]["key"], data["issues"][0])
        self.assertIn("learned", data["capture"])


if __name__ == "__main__":
    unittest.main()
