# Tests for the Health page, the AI Model Supervisor and LAN mode (2026-11-22).
# Run from the project folder:  python -m unittest tests.test_health -v

import os
import tempfile
import time
import unittest
from unittest import mock

import cv2
import numpy as np

import config
from core.model_supervisor import ModelSupervisor
from web import health
from database import db

NOW = 1_800_000_000


def probs(index, top=0.8):
    p = np.full(7, (1 - top) / 6)
    p[index] = top
    return p


class TestSupervisor(unittest.TestCase):
    def test_percentages_and_agreement(self):
        s = ModelSupervisor()
        for i in range(40):
            s.add_read(probs=probs(5), pair=(probs(5), probs(5 if i < 30 else 6)), now=NOW)      # sad, 75% agree
        for i in range(10):
            s.add_read(skipped="dark", now=NOW)
        lesson = s.summary(NOW)["lesson"]
        self.assertEqual(lesson["reads"], 50)
        self.assertEqual(lesson["dark_pct"], 20.0)
        self.assertEqual(lesson["skipped_pct"], 20.0)
        self.assertEqual(lesson["agree_pct"], 75.0)
        self.assertEqual(lesson["emotions"]["sad"], 100.0)
        self.assertIn("dark", lesson["warnings"])                 # 20% too dark -> "turn on the lights"
        self.assertIn("one_emotion", lesson["warnings"])

    def test_low_confidence_side_far(self):
        s = ModelSupervisor()
        for i in range(40):
            s.add_read(probs=probs(4, 0.4 if i % 2 else 0.9), side=i < 20, far=i < 4, now=NOW)
        n = s.summary(NOW)["lesson"]
        self.assertEqual((n["low_conf_pct"], n["side_pct"], n["far_pct"]), (50.0, 50.0, 10.0))
        self.assertIsNone(n["agree_pct"])                           # only one model: nothing compared
        self.assertIn("unsure", n["warnings"])
        self.assertIn("side", n["warnings"])

    def test_last_10_minutes_and_reset(self):
        s = ModelSupervisor()
        for _ in range(40):
            s.add_read(skipped="blurry", now=NOW)
        for _ in range(40):
            s.add_read(probs=probs(3), now=NOW + 700)               # 11+ minutes later
        both = s.summary(NOW + 700)
        self.assertEqual(both["lesson"]["reads"], 80)
        self.assertEqual(both["last_10_min"]["reads"], 40)
        self.assertEqual(both["last_10_min"]["blurry_pct"], 0.0)
        s.reset()
        self.assertEqual(s.summary(NOW + 700)["lesson"]["reads"], 0)

    def test_no_warnings_with_too_few_reads(self):
        s = ModelSupervisor()
        for _ in range(config.SUPERVISOR_MIN_READS - 1):
            s.add_read(skipped="dark", now=NOW)
        n = s.summary(NOW)["lesson"]
        self.assertFalse(n["enough"])
        self.assertEqual(n["warnings"], [])

    def test_engine_counts_reads(self):
        from core.engine import BaseEngine
        engine = BaseEngine()
        self.assertEqual(engine.supervisor.summary()["lesson"]["reads"], 0)


class TestStatus(unittest.TestCase):
    def numbers(self, **changes):
        n = {"lesson_running": True, "camera_connected": True, "cpu_pct": 30, "ram_used_pct": 50,
             "processing_fps": 7.0, "delay_ms": 150, "supervisor": None, "last_backup": NOW - 3600}
        n.update(changes)
        return n

    def test_rules(self):
        self.assertEqual(health.status(self.numbers(), NOW), ("green", "reason_ok"))
        self.assertEqual(health.status(self.numbers(lesson_running=False), NOW), ("green", "reason_ready"))
        self.assertEqual(health.status(self.numbers(camera_connected=False), NOW)[0], "red")
        self.assertEqual(health.status(self.numbers(cpu_pct=85), NOW), ("yellow", "reason_cpu_busy"))
        self.assertEqual(health.status(self.numbers(processing_fps=3.0), NOW), ("yellow", "reason_slow"))
        self.assertEqual(health.status(self.numbers(last_backup=None), NOW), ("yellow", "reason_backup"))
        dark = {"last_10_min": {"warnings": ["dark"]}}
        self.assertEqual(health.status(self.numbers(supervisor=dark), NOW), ("yellow", "warn_dark"))

    def test_every_reason_has_a_text(self):
        import inspect
        import re
        from core import model_supervisor
        from web import i18n
        texts = i18n.js_texts("en")
        keys = set(re.findall(r'"(reason_\w+)"', inspect.getsource(health.status)))
        keys |= {"warn_" + w for _, _, w in model_supervisor.WARNINGS} | {"warn_disagree", "warn_one_emotion"}
        for key in keys:
            self.assertIn("health." + key, texts, key)


class TestPagesAndLan(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.patch = mock.patch.object(config, "DATABASE_PATH", os.path.join(self.folder, "t.db"))
        self.patch.start()
        db.init_db()
        self.teacher = db.get_user_by_email(db.DEFAULT_ACCOUNTS[0]["email"])
        self.admin = db.get_user_by_email(db.DEFAULT_ACCOUNTS[1]["email"])

    def tearDown(self):
        self.patch.stop()

    def client(self, user):
        import app as dashboard
        from core.demo import DemoEngine
        dashboard.app.config["ENGINE"] = DemoEngine(seed=0)
        dashboard.app.config["TESTING"] = True
        client = dashboard.app.test_client()
        if user:
            with client.session_transaction() as s:
                s["user_id"] = user["id"]
                s["last_seen"] = time.time()
        return client

    def test_admin_only(self):
        self.assertEqual(self.client(self.teacher).get("/health").status_code, 403)
        self.assertEqual(self.client(self.teacher).get("/api/health").status_code, 403)
        self.assertEqual(self.client(None).get("/api/health").status_code, 401)
        self.assertEqual(self.client(None).get("/health").status_code, 302)          # -> login
        admin = self.client(self.admin)
        self.assertEqual(admin.get("/health").status_code, 200)        # 2026-11-25: the full page is back
        self.assertIn('href="/health"', admin.get("/setup").data.decode())   # and linked from Setup
        data = admin.get("/api/health").get_json()
        for key in ("cpu_pct", "ram_used_pct", "uptime_seconds", "camera_connected", "resolution", "camera_fps",
                    "processing_fps", "ms_per_face", "delay_ms", "model_set", "database_mb", "last_backup",
                    "status", "reason", "supervisor", "capture"):
            self.assertIn(key, data)
        self.assertEqual(data["model_set"], config.LIVE_MODEL_SET)
        self.assertEqual(len(data["capture"]["yes_rates"]), 4)

    def test_lan_switch(self):
        import app as dashboard
        self.assertFalse(db.get_lan_mode())                                   # OFF by default
        self.assertFalse(dashboard.lan_mode_on())
        headers = {"X-Requested-With": "fetch"}
        self.assertEqual(self.client(self.teacher).post("/api/lan", json={"on": True}, headers=headers).status_code, 403)
        self.assertFalse(db.get_lan_mode())
        answer = self.client(self.admin).post("/api/lan", json={"on": True}, headers=headers).get_json()
        self.assertTrue(answer["on"])
        self.assertTrue(db.get_lan_mode())
        self.assertTrue(dashboard.lan_mode_on())
        self.client(self.admin).post("/api/lan", json={"on": False}, headers=headers)
        self.assertFalse(db.get_lan_mode())

    def test_internet_address_still_refused(self):
        client = self.client(self.admin)
        self.assertEqual(client.get("/health", environ_base={"REMOTE_ADDR": "8.8.8.8"}).status_code, 403)
        self.assertEqual(client.get("/health", environ_base={"REMOTE_ADDR": "192.168.1.50"}).status_code, 200)
        self.assertEqual(client.get("/setup", environ_base={"REMOTE_ADDR": "192.168.1.50"}).status_code, 200)


class TestLanStream(unittest.TestCase):
    def test_small_jpeg_for_other_devices(self):
        import app as dashboard
        frame = np.random.default_rng(0).integers(0, 255, (720, 1280, 3), dtype=np.uint8)
        big = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()
        small = dashboard.small_jpeg(big)
        picture = cv2.imdecode(np.frombuffer(small, np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(picture.shape[1], config.LAN_STREAM_WIDTH)
        self.assertLess(len(small), len(big) / 2)
        self.assertIs(dashboard.small_jpeg(big), small)                      # made once per picture

    def test_serve_falls_back_without_waitress(self):
        import app as dashboard
        fake_app = mock.Mock()
        with mock.patch.dict("sys.modules", {"waitress": None}):
            name = dashboard.serve(fake_app, "127.0.0.1", 5999)
        self.assertIn("Flask", name)
        fake_app.run.assert_called_once()
        self.assertEqual(fake_app.run.call_args.kwargs["host"], "127.0.0.1")


if __name__ == "__main__":
    unittest.main()
