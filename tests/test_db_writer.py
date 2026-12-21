# Phase 1 (Dec 2026): background database writer (database/db_writer.py) + pending-writes file - regression tests
#  - the camera thread never waits, also while the database is locked
#  - temporary lock -> retried, saved once (no duplicate); permanent failure / queue overflow -> kept in the file,
#    counted, written at the next start (never silently lost, never twice)
#  - one bad write does not stop the others; the order of writes is kept
#  - Stop waits for the queue (flush): the lesson is complete before its summary
#  - after a crash the lost intervals are identified ('missing'; 'write_failed' while waiting in the file)
# Run from the project folder:  python -m unittest tests.test_db_writer -v

import os
import sqlite3
import tempfile
import threading
import time
import unittest
from unittest import mock

import config
from core.demo import DemoEngine
from database import db, pending_writes
from database.db_writer import DatabaseWriter
from web.history import SessionSaver
from web.observation_quality import lesson_quality

RECORD = {"total": 3, "high": 1, "medium": 1, "low": 1, "engagement_pct": 50.0, "low_share_pct": 33.3,
          "emotion_counts": {"happy": 1, "neutral": 1, "sad": 1}, "quality": "valid"}


class WriterCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "writer.db")
        self.addCleanup(self.restore, saved)
        db.init_db()
        self.teacher = db.get_user_by_email("teacher@smartclassroom.local")
        self.lesson = db.start_session(time.time(), "C", False, self.teacher["id"], 1, True, interval_seconds=1.0)

    def restore(self, saved):
        config.DATABASE_PATH = saved
        self.folder.cleanup()

    def records(self, lesson=None):
        with db.connect() as c:
            return [r[0] for r in c.execute("SELECT interval_index FROM records WHERE session_id = ? ORDER BY interval_index",
                                            (lesson or self.lesson,))]

    def hold_lock(self, seconds):
        """Another program holds the database for a while (like a long clean-up)."""
        ready = threading.Event()

        def hold():
            holder = sqlite3.connect(config.DATABASE_PATH)
            holder.execute("BEGIN IMMEDIATE")
            ready.set()
            time.sleep(seconds)
            holder.rollback()
            holder.close()
        thread = threading.Thread(target=hold)
        thread.start()
        ready.wait()
        return thread


class TestWriter(WriterCase):
    def test_camera_thread_never_waits_and_a_short_lock_is_retried_once(self):
        writer = DatabaseWriter(retries=3)
        holder = self.hold_lock(1.5)
        with mock.patch.object(config, "DATABASE_BUSY_TIMEOUT_SECONDS", 0.3):
            start = time.perf_counter()
            for k in range(20):
                writer.submit("add_record", self.lesson, dict(RECORD, time=k, interval=k))
            waited = time.perf_counter() - start
            holder.join()
            self.assertTrue(writer.flush(20))
        self.assertLess(waited, 0.1)                                    # 20 puts while the file is locked
        self.assertEqual(self.records(), list(range(20)))               # all saved, each once
        stats = writer.snapshot()
        self.assertGreaterEqual(stats["retries"], 1)
        self.assertEqual((stats["failed"], stats["overflow"]), (0, 0))
        self.assertGreater(stats["delay_ms"]["max"], 300)               # the queue delay is measured

    def test_same_interval_twice_is_saved_once(self):
        writer = DatabaseWriter()
        for _ in range(3):
            writer.submit("add_record", self.lesson, dict(RECORD, time=1.0, interval=7))
        writer.flush(10)
        self.assertEqual(self.records(), [7])

    def test_permanent_failure_is_kept_in_the_file_and_written_at_next_start(self):
        writer = DatabaseWriter(retries=0)
        holder = self.hold_lock(1.5)
        with mock.patch.object(config, "DATABASE_BUSY_TIMEOUT_SECONDS", 0.2):
            for k in range(5):
                writer.submit("add_record", self.lesson, dict(RECORD, time=k, interval=k))
            writer.flush(10)
        holder.join()
        self.assertEqual(self.records(), [])
        self.assertEqual(writer.snapshot()["failed"], 5)
        self.assertEqual(len(pending_writes.read()), 5)                 # nothing silently lost
        self.assertEqual(pending_writes.failed_intervals(self.lesson), {0, 1, 2, 3, 4})
        db.init_db()                                                    # next start: written now
        self.assertEqual(self.records(), [0, 1, 2, 3, 4])
        self.assertEqual(pending_writes.read(), [])
        pending_writes.append([("add_record", (self.lesson, dict(RECORD, time=0, interval=0)))], "again")
        self.assertEqual(pending_writes.replay(), {"replayed": 1, "still_waiting": 0})
        self.assertEqual(self.records(), [0, 1, 2, 3, 4])               # a second replay: no duplicate

    def test_queue_overflow_is_counted_and_kept(self):
        writer = DatabaseWriter(max_items=3, retries=0)
        holder = self.hold_lock(1.0)
        with mock.patch.object(config, "DATABASE_BUSY_TIMEOUT_SECONDS", 2.0):
            accepted = [writer.submit("add_record", self.lesson, dict(RECORD, time=k, interval=k)) for k in range(10)]
            holder.join()
            writer.flush(15)
        self.assertIn(False, accepted)
        stats = writer.snapshot()
        self.assertGreater(stats["overflow"], 0)
        self.assertEqual(stats["kept_in_file"], stats["overflow"] + stats["failed"])
        saved, waiting = len(self.records()), len(pending_writes.read())
        self.assertEqual(saved + waiting, 10)                           # every second either saved or kept
        db.init_db()
        self.assertEqual(self.records(), list(range(10)))

    def test_one_bad_write_does_not_stop_the_others_and_order_is_kept(self):
        writer = DatabaseWriter()
        writer.submit("add_record", 99999, dict(RECORD, time=1, interval=0))          # no such lesson (foreign key)
        writer.submit("add_tip_feedback", self.lesson, {"alert_number": 1, "tip_id": "poll", "verdict": "tried",
                                                        "source": "standard", "time": 50.0, "reaction_seconds": 3,
                                                        "engagement_before": 40.0, "low_share_before": 30.0})
        writer.submit("add_tip_result", self.lesson, {"tip_id": "poll", "time": 50.0, "engagement_after": 55.0,
                                                      "low_share_after": 20.0})        # must come after the insert
        writer.submit("add_record", self.lesson, dict(RECORD, time=2, interval=1))
        writer.flush(10)
        self.assertEqual(self.records(), [1])
        tip = db.get_tip_feedback(self.lesson)[0]
        self.assertEqual(tip["engagement_after"], 55.0)
        self.assertEqual(writer.snapshot()["failed"], 1)
        self.assertEqual(pending_writes.read()[0]["call"], "add_record")


class TestLessonWithWriter(WriterCase):
    def test_stop_waits_for_every_second_before_the_summary(self):
        writer = DatabaseWriter()
        engine = DemoEngine(seed=0)
        engine.listener = saver = SessionSaver(writer=writer)
        engine.start_session()
        time.sleep(3.3)
        engine.stop_session()
        lesson = saver.session_id
        quality = lesson_quality(lesson)
        self.assertEqual(writer.snapshot()["queue_now"], 0)
        self.assertEqual(quality["duplicates"], 0)
        inside = [r for r in db.get_records(lesson) if r["interval_index"] < quality["expected"]]
        self.assertEqual(len(inside), quality["recorded"])               # (the unfinished last second is extra)
        self.assertIsNotNone(db.get_summary(lesson))
        self.assertEqual(db.get_session(lesson)["status"], "completed")

    def test_crash_identifies_the_lost_intervals(self):
        start = time.time() - 3600
        lesson = db.start_session(start, "C", False, self.teacher["id"], 1, True, interval_seconds=1.0)
        for k in (0, 1, 4):
            db.add_record(lesson, dict(RECORD, time=start + k, interval=k))
        pending_writes.append([("add_record", (lesson, dict(RECORD, time=start + 2, interval=2)))], "locked")
        with mock.patch.object(pending_writes, "replay", return_value={"replayed": 0, "still_waiting": 1}):
            db.init_db()                                               # the database refuses the replay this time
        gaps = sorted((g["first_interval"], g["last_interval"], g["reason"]) for g in db.get_gaps(lesson))
        self.assertEqual(gaps, [(2, 2, "write_failed"), (3, 3, "missing")])
        self.assertEqual(db.get_session(lesson)["status"], "interrupted")


if __name__ == "__main__":
    unittest.main()
