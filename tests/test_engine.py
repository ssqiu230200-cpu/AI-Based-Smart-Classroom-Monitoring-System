# Tests for core/engine.py + core/demo.py (uses demo mode: no camera, no model)
# Run from the project folder:  python -m unittest discover tests -v

import json
import sys
import time
import unittest

from core.demo import DemoEngine
from core.engine import minute_history


class TestDemoEngine(unittest.TestCase):
    def test_demo_session(self):
        engine = DemoEngine(seed=1)
        engine.start_session()
        time.sleep(2.5)
        snap = engine.snapshot()

        self.assertTrue(snap["running"])
        self.assertTrue(snap["demo"])
        self.assertTrue(snap["camera"]["connected"])
        self.assertGreaterEqual(snap["stats"]["total"], 20)          # 24 students, a few may look away
        self.assertLessEqual(snap["stats"]["total"], 24)
        self.assertEqual(snap["stats"]["total"], len(snap["students"]))
        self.assertEqual(snap["students"][0]["id"], "S01")
        self.assertIsNotNone(engine.latest_jpeg())
        self.assertGreaterEqual(len(engine.timeline_copy()), 2)       # one record per second
        json.dumps(snap)                                              # must be ready for /api/live

        engine.stop_session()
        snap = engine.snapshot()
        self.assertFalse(snap["running"])
        self.assertIsNone(engine.latest_jpeg())                       # picture dropped on stop

    def test_demo_does_not_load_tensorflow(self):
        self.assertNotIn("tensorflow", sys.modules.get("core.demo").__dict__)
        engine = DemoEngine(seed=2)
        engine.start_session()
        time.sleep(0.5)
        engine.stop_session()
        # Only fails if something imported TensorFlow on the demo path
        if "models.classifier" not in sys.modules:
            self.assertNotIn("tensorflow", sys.modules)

    def test_settings_apply_live(self):
        engine = DemoEngine(seed=3)
        engine.apply_settings(threshold=40, trigger_seconds=60, sound=True, show_labels=False, discreet=False)
        settings = engine.snapshot()["settings"]
        self.assertEqual(settings, {"threshold": 40, "trigger_seconds": 60, "sound": True, "show_labels": False,
                                    "discreet": False})


class TestMinuteHistory(unittest.TestCase):
    def test_averages_per_minute_and_keeps_last_minutes(self):
        timeline = []
        for minute in range(10):
            for second in range(60):
                timeline.append({"minute": f"09:{minute:02d}", "high": 10, "medium": second % 2 * 4, "low": 2})
        history = minute_history(timeline, minutes=8)
        self.assertEqual(len(history), 8)
        self.assertEqual(history[0]["minute"], "09:02")
        self.assertEqual(history[-1], {"minute": "09:09", "high": 10, "medium": 2, "low": 2})


if __name__ == "__main__":
    unittest.main()
