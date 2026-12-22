# ============================================================
# SMART CLASSROOM - Chapter 4: functional test of the alerts
# Part A: 10 test cases with an exact (simulated) clock - checks the rules:
#         threshold, trigger time, resolving, short dips, live setting changes.
# Part B: one REAL-TIME test through the whole system (engine + database):
#         the class goes above the threshold, how many seconds until the alert?
# No camera and no AI model needed.
#
#   python tools\evaluation\alert_test.py
# Output: results\alert_tests.json  (used by tools\evaluation\chapter4_report.py)
# ============================================================

import json
import os
import sys
import tempfile
import time

# Lets this script find config.py and core/ in the project folder
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from core.engagement import ENGAGEMENT_MAP, AlertMonitor, class_stats
from core.engine import BaseEngine
from database import db
from web.history import SessionSaver

OUTPUT = os.path.join("results", "alert_tests.json")


def classroom(high=0, medium=0, low=0):
    """Class numbers for a class with this many High / Medium / Low students."""
    students = ([{"emotion": "happy"}] * high + [{"emotion": "neutral"}] * medium + [{"emotion": "sad"}] * low)
    for s in students:
        s["level"] = ENGAGEMENT_MAP[s["emotion"]]
    return class_stats(students)


LOW_29 = classroom(high=9, medium=8, low=7)        # 7/24 = 29% low   (above 25%)
LOW_17 = classroom(high=12, medium=8, low=4)       # 4/24 = 17% low   (below 25%)
LOW_25 = classroom(high=12, medium=6, low=6)       # 6/24 = 25% low   (exactly the threshold)
EMPTY = classroom()


def run(timeline, threshold=25, trigger=30, changes=None):
    """timeline: list of (seconds, class numbers). Calls the monitor once per second.
    changes: {second: (threshold, trigger)} to change the settings while running."""
    monitor = AlertMonitor(threshold, trigger)
    events, t = [], 0
    for seconds, stats in timeline:
        for _ in range(seconds):
            if changes and t in changes:
                monitor.threshold, monitor.trigger_seconds = changes[t]
            event = monitor.update(t, stats)
            if event:
                events.append((t, event))
            t += 1
    return events, monitor


def part_a():
    cases = [
        ("TC1", "Low share 17% (below 25%) for 2 min", "No alert",
         lambda: run([(120, LOW_17)])[0] == []),
        ("TC2", "Low share 29% for 29 s", "No alert (trigger time not reached)",
         lambda: run([(29, LOW_29)])[0] == []),
        ("TC3", "Low share 29% for 40 s", "Alert after exactly 30 s",
         lambda: run([(40, LOW_29)])[0] == [(30, "started")]),
        ("TC4", "Low share exactly 25% for 2 min", "No alert (must be ABOVE the threshold)",
         lambda: run([(120, LOW_25)])[0] == []),
        ("TC5", "29% for 50 s, then 17%", "Alert at 30 s, resolved at 50 s",
         lambda: run([(50, LOW_29), (10, LOW_17)])[0] == [(30, "started"), (50, "resolved")]),
        ("TC6", "29% for 20 s, 1 s at 17%, then 29% again", "Timer restarts: alert at 51 s, not 30 s",
         lambda: run([(20, LOW_29), (1, LOW_17), (40, LOW_29)])[0] == [(51, "started")]),
        ("TC7", "17% low; threshold changed 25% -> 10% at 10 s", "Alert 30 s after the change (at 40 s)",
         lambda: run([(60, LOW_17)], changes={10: (10, 30)})[0] == [(40, "started")]),
        ("TC8", "29% for 3 min with trigger 1 min / 2 min", "Alert at 60 s / at 120 s",
         lambda: run([(180, LOW_29)], trigger=60)[0] == [(60, "started")]
         and run([(180, LOW_29)], trigger=120)[0] == [(120, "started")]),
        ("TC9", "No faces in the picture for 2 min", "No alert",
         lambda: run([(120, EMPTY)])[0] == []),
        ("TC10", "Three low periods of 45 s in one lesson", "3 separate alerts, all resolved",
         lambda: [e for _, e in run([(45, LOW_29), (20, LOW_17)] * 3)[0]] == ["started", "resolved"] * 3),
    ]
    results = []
    for case_id, scenario, expected, check in cases:
        passed = bool(check())
        results.append({"id": case_id, "scenario": scenario, "expected": expected, "passed": passed})
        print(f"{case_id:5} {'PASS' if passed else 'FAIL'}  {scenario}  ->  {expected}")
    return results


class ScriptedEngine(BaseEngine):
    """An engine without camera: the class is engaged for 3 s, then 29% low until stopped."""
    is_demo = True
    camera_name = "Scripted test class"

    def _run(self):
        start = time.time()
        while self.running:
            low = 7 if time.time() - start >= 3 else 2
            students = [student(i, "happy") for i in range(24 - low)] + [student(i, "sad") for i in range(24 - low, 24)]
            self._publish(students, None, 10.0, 1.0, "test")
            time.sleep(0.1)


def student(number, emotion):
    """A student state like engagement.student_state() makes it."""
    level = ENGAGEMENT_MAP[emotion]
    return {"id": f"S{number + 1:02d}", "name": f"Student {number + 1:02d}", "box": (0, 0, 10, 10),
            "emotion": emotion, "confidence": 90.0, "level": level,
            "participating": level != "Low", "engaged_pct": 100.0}


def part_b(trigger_seconds=5):
    """Real time: how long from 'class goes above the threshold' to 'alert saved in the database'?"""
    real_db = config.DATABASE_PATH
    folder = tempfile.TemporaryDirectory()
    config.DATABASE_PATH = os.path.join(folder.name, "alert_test.db")      # temporary, deleted afterwards
    engine = ScriptedEngine()
    try:
        db.init_db()
        engine.listener = saver = SessionSaver()
        engine.apply_settings(threshold=25, trigger_seconds=trigger_seconds)
        engine.start_session()
        went_above = engine.session_start + 3
        alert_seen = None
        while time.time() - engine.session_start < 3 + trigger_seconds + 5:
            if alert_seen is None and engine.snapshot()["active_alert"]:
                alert_seen = time.time()
            time.sleep(0.05)
        engine.stop_session()
        saved = db.get_alerts(saver.session_id)
        delay = round(alert_seen - went_above, 2) if alert_seen else None
        result = {
            "trigger_seconds": trigger_seconds,
            "measured_delay_s": delay,
            "alert_saved_in_database": len(saved) == 1,
            "saved_low_pct": saved[0]["peak_low_pct"] if saved else None,
            "saved_main_emotion": saved[0]["main_emotion"] if saved else None,
            "passed": delay is not None and abs(delay - trigger_seconds) <= 1.5 and len(saved) == 1,
        }
    finally:
        engine.stop_session()                      # always stop, so the temporary database can be deleted
        config.DATABASE_PATH = real_db
        folder.cleanup()
    print(f"\nReal-time test: trigger {trigger_seconds} s, alert appeared after {result['measured_delay_s']} s, "
          f"saved in database: {result['alert_saved_in_database']} -> {'PASS' if result['passed'] else 'FAIL'}")
    return result


def main():
    print("Part A - alert rules (simulated clock)\n")
    report = {"cases": part_a(), "real_time": part_b()}
    os.makedirs("results", exist_ok=True)
    with open(OUTPUT, "w") as f:
        json.dump(report, f, indent=2)
    passed = sum(c["passed"] for c in report["cases"]) + report["real_time"]["passed"]
    print(f"\n{passed} of {len(report['cases']) + 1} alert tests passed. Saved {OUTPUT}")


if __name__ == "__main__":
    main()
