# Phase 1 (Dec 2026): fixed per-second schedule (timer drift fix) + observation quality - regression tests
#  - every interval with a frame gets exactly one record; the schedule never drifts; nothing is duplicated
#  - intervals without a frame become gaps with a reason, never filled and never 0 %
#  - quality labels of a saved second; recording completeness and valid coverage are counted separately
#  - the unique key (lesson, interval) for new records; older records with the same time stamp still allowed
#  - minute rows of NEW lessons: a minute without faces is not saved as 0 %; identical values when faces were seen
#  - migration version 3: apply / again / rollback / apply keeps every row
# Run from the project folder:  python -m unittest tests.test_interval_schedule -v

import math
import os
import random
import tempfile
import time
import unittest
from unittest import mock

import config
from core.demo import DemoEngine
from core.intervals import IntervalClock, record_quality
from tools.database import migrate_database
from database import db, migrations
from web.history import SessionSaver
from web.observation_quality import lesson_quality

RECORD = {"total": 3, "high": 1, "medium": 1, "low": 1, "engagement_pct": 50.0, "low_share_pct": 33.3,
          "emotion_counts": {"happy": 1, "neutral": 1, "sad": 1}}


def frame_times(seconds, fps=6.5, seed=1, start=1000.0):
    """Frame moments of a camera loop: ~fps with random jitter (like the real loop, 120-220 ms per frame)."""
    rng, t, out = random.Random(seed), start, []
    while t < start + seconds:
        t += rng.uniform(0.8, 1.4) / fps
        out.append(t)
    return out


def legacy_records(times, interval=1.0):
    """The OLD rule: a record when 1 s passed since the last record (at the first frame after that)."""
    last, records = 0.0, []
    for t in times:
        if t - last >= interval:
            last = t
            records.append(t)
    return records


class TestIntervalClock(unittest.TestCase):
    def test_every_interval_once_and_no_drift_where_the_old_rule_lost_seconds(self):
        times = frame_times(3600)                                      # a 60-minute lesson
        clock = IntervalClock(1.0)
        clock.start(1000.0, 5000.0)
        intervals = []
        for t in times:
            k, gaps = clock.observe(t, t + 0.15)
            self.assertEqual(gaps, [])
            if k is not None:
                intervals.append(k)
        self.assertEqual(intervals, list(range(len(intervals))))      # 0, 1, 2, ... no hole, no duplicate
        expected, _ = clock.finish(4600.0)
        self.assertEqual(expected, 3600)
        self.assertGreaterEqual(len(intervals), 3599)
        drift = clock.drift()
        self.assertLess(drift["max_ms"], 1000)                         # always inside its own interval
        # the old rule on the SAME frames: the lateness adds up and seconds go missing
        self.assertLess(len(legacy_records(times)), 0.95 * 3600)

    def test_late_interval_is_found_without_moving_the_schedule(self):
        clock = IntervalClock(1.0)
        clock.start(0.0, 100.0)
        self.assertEqual(clock.observe(0.9, 0.95)[0], 0)
        self.assertEqual(clock.observe(1.99, 2.0)[0], 1)              # late in its interval ...
        self.assertEqual(clock.observe(2.01, 2.1)[0], 2)              # ... the next one still starts at 2.0
        self.assertEqual(clock.wall(2.01), 102.01)

    def test_two_frames_in_one_interval_and_old_frames_make_no_record(self):
        clock = IntervalClock(1.0)
        clock.start(0.0, 0.0)
        self.assertEqual(clock.observe(0.2, 0.3)[0], 0)
        self.assertIsNone(clock.observe(0.6, 0.7)[0])                  # same interval: live view only
        self.assertIsNone(clock.observe(0.6, 0.9)[0])                  # the same picture again (stale)
        self.assertEqual(clock.recorded, 1)

    def test_gaps_have_a_reason_and_are_never_filled(self):
        clock = IntervalClock(1.0)
        clock.start(0.0, 0.0)
        clock.observe(0.1, 0.2)
        clock.note("camera_disconnected")
        k, gaps = clock.observe(4.2, 4.3)
        self.assertEqual(k, 4)
        self.assertEqual(gaps, [{"first": 1, "last": 3, "reason": "camera_disconnected"}])
        k, gaps = clock.observe(7.1, 7.2)                               # no frame for ~3 s: processing too slow
        self.assertEqual(gaps, [{"first": 5, "last": 6, "reason": "processing_delayed"}])
        clock.observe(7.5, 7.6)
        clock.observe(7.5, 8.5)                                         # the same picture again
        k, gaps = clock.observe(9.3, 9.4)
        self.assertEqual(gaps, [{"first": 8, "last": 8, "reason": "stale"}])
        clock.observe(10.1, 10.2)
        clock.observe(10.9, 10.95)
        clock.observe(10.97, 11.7)                                      # taken in interval 10, shown in 11
        k, gaps = clock.observe(12.05, 12.2)                            # no frame TAKEN in 11, no known cause
        self.assertEqual(gaps, [{"first": 11, "last": 11, "reason": "missing"}])
        expected, gaps = clock.finish(15.5)                             # 15 complete intervals
        self.assertEqual(expected, 15)
        self.assertEqual(gaps, [{"first": 13, "last": 14, "reason": "missing"}])

    def test_quality_labels(self):
        happy = {"emotion": "happy", "confidence": 80.0}
        unsure = {"emotion": "sad", "confidence": 30.0}
        head_only = {"emotion": None, "confidence": 0.0}
        self.assertEqual(record_quality({"total": 0}, []), "no_faces")
        self.assertEqual(record_quality({"total": 1}, [head_only]), "insufficient")
        self.assertEqual(record_quality({"total": 2}, [unsure, unsure]), "low_confidence")
        self.assertEqual(record_quality({"total": 2}, [happy, unsure]), "valid")       # mean 55 % >= 50 %


class DatabaseCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "schedule.db")
        self.addCleanup(self.restore, saved)
        db.init_db()
        self.teacher = db.get_user_by_email("teacher@smartclassroom.local")

    def restore(self, saved):
        config.DATABASE_PATH = saved
        self.folder.cleanup()

    def count(self, sql, values=()):
        with db.connect() as c:
            return c.execute(sql, values).fetchone()[0]


class TestSavedSchedule(DatabaseCase):
    def test_one_row_per_lesson_and_interval_but_old_style_records_still_allowed(self):
        lesson = db.start_session(time.time(), "C", False, self.teacher["id"], 1, True, interval_seconds=1.0)
        self.assertTrue(db.add_record(lesson, dict(RECORD, time=1.0, interval=0, quality="valid")))
        self.assertFalse(db.add_record(lesson, dict(RECORD, time=1.2, interval=0, quality="valid")))   # a retry
        self.assertTrue(db.add_record(lesson, dict(RECORD, time=5.0)))      # no interval (tests, older tools) ...
        self.assertTrue(db.add_record(lesson, dict(RECORD, time=5.0)))      # ... same time twice: still allowed
        self.assertEqual(self.count("SELECT COUNT(*) FROM records WHERE session_id = ?", (lesson,)), 3)

    def test_demo_lesson_is_saved_on_the_schedule(self):
        engine = DemoEngine(seed=0)
        engine.listener = saver = SessionSaver()
        engine.start_session()
        time.sleep(4.3)
        engine.stop_session()
        lesson = saver.session_id
        row = db.get_session(lesson)
        self.assertEqual((row["status"], row["interval_seconds"]), ("completed", 1.0))
        self.assertGreaterEqual(row["expected_intervals"], 4)
        records = db.get_records(lesson)
        intervals = [r["interval_index"] for r in records]
        self.assertEqual(len(intervals), len(set(intervals)))           # never twice
        for r in records:                                               # the observation lies in its own interval
            offset = r["observed_at"] - row["started_at"] - r["interval_index"]
            self.assertTrue(-0.01 <= offset < 1.01, offset)
            self.assertIn(r["quality"], migrations.RECORD_QUALITIES)
        quality = lesson_quality(lesson)
        self.assertEqual(quality["duplicates"], 0)
        self.assertEqual(quality["unexplained"], 0)
        self.assertEqual(quality["recorded"] + sum(quality["gaps_by_reason"].values()), quality["expected"])
        self.assertLessEqual(quality["valid_coverage_pct"], quality["recording_completeness_pct"])

    def test_interrupted_lesson_gets_its_missing_intervals_as_gaps(self):
        start = time.time() - 3600
        lesson = db.start_session(start, "C", False, self.teacher["id"], 1, True, interval_seconds=1.0)
        for k in (0, 1, 2, 5, 6):
            db.add_record(lesson, dict(RECORD, time=start + k + 0.1, interval=k, quality="valid"))
        db.init_db()                                                    # restart after a crash
        row = db.get_session(lesson)
        self.assertEqual((row["status"], row["expected_intervals"]), ("interrupted", 7))
        gaps = [(g["first_interval"], g["last_interval"], g["reason"]) for g in db.get_gaps(lesson)]
        self.assertEqual(gaps, [(3, 4, "missing")])
        quality = lesson_quality(lesson)
        self.assertEqual((quality["recorded"], quality["recording_completeness_pct"]), (5, round(500 / 7, 2)))
        self.assertEqual(len(db.get_records(lesson)), 5)                # nothing invented


class TestMinuteRows(DatabaseCase):
    """The approved change for NEW lessons: a minute without usable faces is not saved as 0 % engagement."""

    def minute_rows(self, records):
        saver = SessionSaver()
        saver("session_started", {"started_at": 0.0, "class_name": "C", "demo": False, "interval_seconds": 1.0})
        for r in records:
            saver("record", {"record": r, "alert": None})
        saver("session_stopped", {"ended_at": 180.0, "expected_intervals": 180, "interval_seconds": 1.0})
        return db.get_minutes(saver.session_id), db.get_summary(saver.session_id)

    def lesson(self, scheduled):
        records = []
        for k in range(180):
            faces = 0 if 60 <= k < 120 else 3                           # minute 2: nobody in view
            r = dict(RECORD, time=k + 0.2, total=faces, engagement_pct=50.0 if faces else 0.0,
                     low_share_pct=33.3 if faces else 0.0, high=1 if faces else 0, medium=1 if faces else 0,
                     low=1 if faces else 0)
            if scheduled:
                r.update(interval=k, quality="valid" if faces else "no_faces")
            records.append(r)
        return records

    def test_new_lesson_minute_without_faces_is_not_zero(self):
        minutes, summary = self.minute_rows(self.lesson(scheduled=True))
        self.assertEqual([round(m["time"]) for m in minutes], [0, 120])  # minute 60-120 has no value at all
        self.assertTrue(all(m["engagement_pct"] == 50.0 for m in minutes))
        self.assertEqual(summary["avg_engagement"], 50.0)

    def test_values_with_faces_are_identical_and_old_records_unchanged(self):
        new_minutes, new_summary = self.minute_rows(self.lesson(scheduled=True))
        old_minutes, old_summary = self.minute_rows(self.lesson(scheduled=False))
        self.assertEqual([round(m["time"]) for m in old_minutes], [0, 60, 120])   # old rule: the 0 % minute stays
        self.assertEqual(old_minutes[1]["engagement_pct"], 0.0)
        same = [dict(m) for m in old_minutes if m["students_detected"] > 0]
        for old, new in zip(same, new_minutes):
            for key in ("time", "students_detected", "high_count", "medium_count", "low_count", "low_share",
                        "engagement_pct", "emotions", "activity"):
                self.assertEqual(old[key], new[key], key)
        for key in ("duration_minutes", "avg_students", "avg_engagement", "high_pct", "medium_pct", "low_pct",
                    "emotion_totals"):
            self.assertEqual(old_summary[key], new_summary[key], key)


class TestMigrationVersion3(DatabaseCase):
    def test_apply_again_rollback_apply_keeps_old_duplicate_time_records(self):
        path = config.DATABASE_PATH
        with mock.patch.object(migrate_database, "BACKUPS", os.path.join(self.folder.name, "backups")):
            back = migrate_database.rollback(path, to=2)                # an "old" version-2 database (v1.4.3: 4 -> 2)
            self.assertEqual((back["result"], back["to_version"]), ("OK", 2), back)
            with db.connect() as c:                                     # an old lesson with two records at the same time
                lesson = c.execute("INSERT INTO sessions (class_name, demo, started_at, ended_at, teacher_id) "
                                   "VALUES ('Old', 0, 10, 20, ?)", (self.teacher["id"],)).lastrowid
                for _ in range(2):
                    c.execute("INSERT INTO records (session_id, time, total, high, medium, low, engagement_pct, "
                              "low_share_pct) VALUES (?, 11, 3, 1, 1, 1, 50, 33.3)", (lesson,))
            one = migrate_database.apply(path)
            self.assertEqual(one["result"], "OK", one)
            self.assertEqual(one["tables"]["tables_changed"], [])
            self.assertIn("observation_gaps", one["tables"]["tables_added"])
            self.assertTrue(migrate_database.apply(path)["result"].startswith("already"))
            self.assertEqual(self.count("SELECT COUNT(*) FROM records WHERE session_id = ? AND interval_index IS NULL",
                                        (lesson,)), 2)                  # untouched, no interval number invented
            new = db.start_session(time.time(), "New", False, self.teacher["id"], 1, True, interval_seconds=1.0)
            db.add_record(new, dict(RECORD, time=time.time(), interval=0, quality="valid"))
            db.add_gap(new, {"first": 1, "last": 2, "reason": "missing"})
            back = migrate_database.rollback(path)
            self.assertEqual(back["result"], "OK", back)
            self.assertEqual(back["tables"]["tables_changed"], [])
            self.assertEqual(self.count("SELECT COUNT(*) FROM records"), 3)
            self.assertEqual(migrate_database.apply(path)["result"], "OK")
        with db.connect() as c:
            self.assertEqual(migrations.version(c), migrations.SCHEMA_VERSION)


if __name__ == "__main__":
    unittest.main()
