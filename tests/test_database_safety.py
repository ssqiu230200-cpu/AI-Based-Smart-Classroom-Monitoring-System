# Phase 1 (Dec 2026): database safety and migration (database/migrations.py, tools/database/migrate_database.py).
#  - every connection: foreign keys ON, busy timeout; the database uses WAL and schema version 1
#  - unique key: one minute row per lesson and minute (records: later, with the per-second interval number)
#  - migration: repeatable, all-or-nothing, stops (and changes nothing) when old rows have duplicates
#  - rollback: undoes version 1 in place, keeps rows written after the migration, never brings a photo back
#  - concurrent read + write, a temporary lock, a failed transaction, backup + restore, app start after migration
#  - privacy: after a photo is deleted the -wal file is emptied (no old page with the photo stays)
# Run from the project folder:  python -m unittest tests.test_database_safety -v

import os
import sqlite3
import tempfile
import glob
import threading
import time
import unittest
from unittest import mock

import config
from app import app
from tests.test_capture_database import DatabaseTestCase
from tools.database import migrate_database
from web import capture_store
from database import db, migrations

RECORD = {"total": 3, "high": 1, "medium": 1, "low": 1, "engagement_pct": 50.0, "low_share_pct": 33.3,
          "emotion_counts": {"happy": 1, "neutral": 1, "sad": 1}}


class TempDatabase(unittest.TestCase):
    """A fresh database (version 1) in a temporary folder for each test."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        self.addCleanup(self.restore)
        backups = mock.patch.object(migrate_database, "BACKUPS", os.path.join(self.folder.name, "backups"))
        backups.start()
        self.addCleanup(backups.stop)                     # safety copies go to the temp folder, never the real one
        db.init_db()
        self.teacher = db.get_user_by_email("teacher@smartclassroom.local")
        self.lesson = db.start_session(time.time(), "Test", False, self.teacher["id"], 1, True)

    def restore(self):
        config.DATABASE_PATH = self.saved
        self.folder.cleanup()

    def record(self, at, lesson=None):
        db.add_record(lesson or self.lesson, dict(RECORD, time=at))

    def minute(self, at, lesson=None):
        with db.connect() as connection:
            connection.execute("INSERT INTO session_minutes (session_id, time, students_detected, high_count, medium_count, "
                               "low_count, low_share, engagement_pct, emotions) VALUES (?, ?, 3, 1, 1, 1, 33.3, 50, '{}')",
                               (lesson or self.lesson, at))

    def count(self, sql, values=()):
        with db.connect() as connection:
            return connection.execute(sql, values).fetchone()[0]


class TestConnectionSettings(TempDatabase):
    def test_every_connection_has_foreign_keys_and_busy_timeout(self):
        for _ in range(3):
            with db.connect() as connection:
                self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)
                self.assertEqual(connection.execute("PRAGMA busy_timeout").fetchone()[0],
                                 int(config.DATABASE_BUSY_TIMEOUT_SECONDS * 1000))
        with capture_store.connect() as connection:
            self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)

    def test_wal_and_version(self):
        with db.connect() as connection:
            self.assertEqual(connection.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            self.assertEqual(migrations.version(connection), migrations.SCHEMA_VERSION)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0],
                             migrations.SCHEMA_VERSION)

    def test_foreign_keys_are_enforced(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.record(time.time(), lesson=99999)                 # no such lesson
        self.assertEqual(self.count("SELECT COUNT(*) FROM records WHERE session_id = 99999"), 0)

    def test_one_minute_row_per_lesson_and_minute(self):
        at = time.time()
        self.minute(at)
        with self.assertRaises(sqlite3.IntegrityError):
            self.minute(at)
        self.minute(at + 60)
        self.assertEqual(self.count("SELECT COUNT(*) FROM session_minutes WHERE session_id = ?", (self.lesson,)), 2)

    def test_records_with_the_same_time_are_still_allowed(self):
        # unchanged behaviour (tests/test_alerts.py relies on it); records get their key with the interval number later
        at = time.time()
        self.record(at)
        self.record(at)
        self.assertEqual(self.count("SELECT COUNT(*) FROM records WHERE session_id = ?", (self.lesson,)), 2)

    def test_failed_transaction_leaves_nothing(self):
        with self.assertRaises(RuntimeError):
            with db.connect() as connection:
                connection.execute("INSERT INTO records (session_id, time, total, high, medium, low, engagement_pct, "
                                   "low_share_pct) VALUES (?, 1, 1, 1, 0, 0, 100, 0)", (self.lesson,))
                raise RuntimeError("crash in the middle")
        self.assertEqual(self.count("SELECT COUNT(*) FROM records"), 0)


class TestConcurrency(TempDatabase):
    def test_reader_does_not_block_writer(self):
        reader = sqlite3.connect(config.DATABASE_PATH)
        reader.execute("BEGIN")
        reader.execute("SELECT COUNT(*) FROM records").fetchone()      # an open read (a page loading)
        start = time.perf_counter()
        self.record(time.time())
        self.assertLess(time.perf_counter() - start, 1.0)              # WAL: no waiting for the reader
        reader.rollback()
        reader.close()

    def test_temporary_lock_waits_instead_of_failing(self):
        ready = threading.Event()

        def hold_write_lock():
            holder = sqlite3.connect(config.DATABASE_PATH)
            holder.execute("BEGIN IMMEDIATE")
            ready.set()
            time.sleep(2)                                              # e.g. a capture save or the clean-up
            holder.commit()
            holder.close()

        thread = threading.Thread(target=hold_write_lock)
        thread.start()
        ready.wait()
        start = time.perf_counter()
        self.record(time.time())                                       # waits (busy timeout), then saves
        waited = time.perf_counter() - start
        thread.join()
        self.assertGreater(waited, 1.0)
        self.assertEqual(self.count("SELECT COUNT(*) FROM records"), 1)

    def test_many_threads_write_and_read(self):
        errors, base = [], time.time()

        def writer(n):
            try:
                for i in range(20):
                    self.record(base + n * 1000 + i)
            except Exception as e:                                     # noqa: BLE001
                errors.append(e)

        def reader():
            try:
                for _ in range(20):
                    db.get_records(self.lesson)
            except Exception as e:                                     # noqa: BLE001
                errors.append(e)

        threads = [threading.Thread(target=writer, args=(n,)) for n in range(4)] + [threading.Thread(target=reader) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(self.count("SELECT COUNT(*) FROM records"), 80)


class TestMigration(TempDatabase):
    def make_version_0(self):
        """Turns the test database back into the old layout (as before 1 Dec 2026)."""
        report = migrate_database.rollback(config.DATABASE_PATH, to=0)
        self.assertEqual(report["result"], "OK", report)

    def test_apply_twice_rollback_apply(self):
        at = time.time()
        for i in range(5):
            self.record(at + i)
        db.end_session(self.lesson, at + 10)
        self.make_version_0()
        first = migrate_database.table_fingerprints(config.DATABASE_PATH)
        old_columns = migrate_database.table_columns(config.DATABASE_PATH)   # v1.4.3: later versions ADD columns

        one = migrate_database.apply(config.DATABASE_PATH)
        self.assertEqual(one["result"], "OK", one)
        self.assertEqual(one["tables"]["tables_changed"], [])
        self.assertIn("schema_migrations", one["tables"]["tables_added"])        # (later versions add more tables)
        self.assertTrue(set(one["tables"]["tables_added"]) <= {"schema_migrations", "observation_gaps", "class_teachers"})   # v4: class_teachers
        self.assertEqual(one["safety_copy"]["integrity"], "ok")

        two = migrate_database.apply(config.DATABASE_PATH)                 # again: nothing to do
        self.assertTrue(two["result"].startswith("already"), two)

        new_lesson = db.start_session(time.time(), "After migration", False, self.teacher["id"], 1, True)
        self.record(time.time(), lesson=new_lesson)                       # a legitimate new row
        back = migrate_database.rollback(config.DATABASE_PATH, to=0)
        self.assertEqual(back["result"], "OK", back)
        self.assertEqual(back["status_after"]["journal_mode"], "delete")
        self.assertEqual(self.count("SELECT COUNT(*) FROM records WHERE session_id = ?", (new_lesson,)), 1)  # kept

        three = migrate_database.apply(config.DATABASE_PATH)
        self.assertEqual(three["result"], "OK", three)
        after = migrate_database.table_fingerprints(config.DATABASE_PATH, old_columns)
        for table in first:                                               # the old rows are all still there
            if table not in ("sessions", "records", "sqlite_sequence"):
                self.assertEqual(after[table], first[table], table)
        self.assertEqual(self.count("SELECT COUNT(*) FROM records WHERE session_id = ?", (self.lesson,)), 5)
        self.assertEqual(self.count("SELECT COUNT(*) FROM schema_migrations"), migrations.SCHEMA_VERSION)

    def test_duplicates_stop_the_migration_and_change_nothing(self):
        self.make_version_0()
        at = time.time()
        self.minute(at)
        self.minute(at)                                                   # old data could have this
        before = migrate_database.table_fingerprints(config.DATABASE_PATH)
        report = migrate_database.apply(config.DATABASE_PATH)
        self.assertTrue(report["result"].startswith("STOPPED"), report)
        self.assertEqual(report["status_before"]["duplicates"]["minutes_unique_time"], 1)
        self.assertEqual(migrate_database.table_fingerprints(config.DATABASE_PATH), before)   # nothing deleted
        with self.assertRaises(migrations.MigrationConflict):
            with db.connect() as connection:
                migrations.apply(connection)
        with db.connect() as connection:
            self.assertEqual(migrations.version(connection), 0)
            self.assertIsNone(connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'minutes_unique_time'").fetchone())

    def test_migration_is_all_or_nothing(self):
        self.make_version_0()
        original = migrations.INDEXES
        migrations.INDEXES = original + [("broken_index", "records", ("no_such_column",))]
        try:
            with self.assertRaises(sqlite3.OperationalError):
                with db.connect() as connection:
                    migrations.apply(connection)
        finally:
            migrations.INDEXES = original
        with db.connect() as connection:
            self.assertEqual(migrations.version(connection), 0)
            names = {r[0] for r in connection.execute("SELECT name FROM sqlite_master")}
        self.assertFalse(names & {"minutes_unique_time", "schema_migrations", "sessions_by_teacher"})

    def test_backup_can_be_restored(self):
        self.record(time.time())
        from tools.database.backup_database import backup
        copy = os.path.join(self.folder.name, "backup.db")
        saved_real = config.REAL_DATABASE_PATH
        config.REAL_DATABASE_PATH = config.DATABASE_PATH
        try:
            backup(copy)
        finally:
            config.REAL_DATABASE_PATH = saved_real
        restored = sqlite3.connect(copy)
        self.assertEqual(restored.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(restored.execute("SELECT COUNT(*) FROM records").fetchone()[0], 1)
        self.assertEqual(restored.execute("PRAGMA user_version").fetchone()[0], migrations.SCHEMA_VERSION)
        restored.close()

    def test_app_starts_after_migration(self):
        db.init_db()                                                      # the start of the dashboard, again
        app.config["TESTING"] = True
        self.assertEqual(app.test_client().get("/login").status_code, 200)


class TestPhotosAndWal(DatabaseTestCase):
    """Where can the bytes of a deleted photo still be? Checked: the database file (all pages, incl. free
    pages), its -wal / -shm / -journal files, SQLite temporary files (etilqs_*) in the temp folder, the
    photo-free backup (tools/database/backup_database.py) and the migration safety copy. NOT checkable from Python:
    disk sectors freed by the file system / SSD, Windows shadow copies, copies made by hand."""

    def setUp(self):
        super().setUp()
        backups = mock.patch.object(migrate_database, "BACKUPS", os.path.join(self.folder.name, "backups"))
        backups.start()
        self.addCleanup(backups.stop)
        self.temp_before = set(self.sqlite_temp_files())

    @staticmethod
    def sqlite_temp_files():
        return glob.glob(os.path.join(tempfile.gettempdir(), "etilqs_*"))

    def encrypted_photo(self, capture_id):
        return self.raw("SELECT image_enc FROM critical_captures WHERE id = ?", (capture_id,))[0][0]

    def files_contain(self, data, extra=()):
        paths = [config.DATABASE_PATH + s for s in ("", "-wal", "-shm", "-journal")]
        paths += [p for p in self.sqlite_temp_files() if p not in self.temp_before] + list(extra)
        found = []
        for path in paths:
            if os.path.exists(path):
                with open(path, "rb") as f:
                    if data in f.read():
                        found.append(os.path.basename(path))
        return found

    def test_photo_bytes_gone_after_delete_and_cleanup(self):
        capture_id = self.capture()
        stored = self.encrypted_photo(capture_id)
        self.assertTrue(stored)
        self.assertTrue(self.files_contain(stored[:64]))                  # the check can see a stored photo
        capture_store.delete_image(capture_id, "deleted_on_request")
        capture_store.vacuum()                                            # what the daily clean-up does after deleting
        self.assertEqual(self.files_contain(stored[:64]), [])

    def test_backups_never_contain_a_photo(self):
        capture_id = self.capture()                                       # a photo that is NOT deleted yet
        stored = self.encrypted_photo(capture_id)
        from tools.database.backup_database import backup
        copy = os.path.join(self.folder.name, "backup.db")
        with mock.patch.object(config, "REAL_DATABASE_PATH", config.DATABASE_PATH):
            backup(copy)
        safety = migrate_database.safety_copy(config.DATABASE_PATH)
        safety_file = os.path.join(safety["folder"], os.path.basename(config.DATABASE_PATH))
        for path in (copy, safety_file):
            with open(path, "rb") as f:
                self.assertNotIn(stored[:64], f.read(), path)
        self.assertEqual(self.encrypted_photo(capture_id), stored)       # the real lesson's photo is untouched

    def test_deleted_photo_is_not_left_in_the_wal_file(self):
        capture_id = self.capture()
        stored = self.encrypted_photo(capture_id)
        self.assertTrue(stored)
        capture_store.delete_image(capture_id, "deleted_on_request")
        wal = config.DATABASE_PATH + "-wal"
        self.assertTrue(not os.path.exists(wal) or os.path.getsize(wal) == 0)
        self.assertFalse(self.files_contain(stored[:64]))

    def test_every_connection_has_secure_delete(self):
        with db.connect() as connection:
            self.assertEqual(connection.execute("PRAGMA secure_delete").fetchone()[0], 1)

    def test_daily_cleanup_leaves_no_photo_in_database_wal_or_shm(self):
        capture_id = self.capture()
        stored = self.encrypted_photo(capture_id)
        with db.connect() as connection:                                  # make it due now
            connection.execute("UPDATE critical_captures SET delete_after = '2000-01-01T00:00:00Z' WHERE id = ?",
                               (capture_id,))
        result = capture_store.cleanup()
        self.assertEqual(result["expired"], 1)
        wal = config.DATABASE_PATH + "-wal"
        self.assertTrue(not os.path.exists(wal) or os.path.getsize(wal) == 0)
        self.assertEqual(self.files_contain(stored[:64]), [])

    def test_blocked_wal_cleanup_is_remembered_and_retried(self):
        capture_id = self.capture()
        stored = self.encrypted_photo(capture_id)
        reader = sqlite3.connect(config.DATABASE_PATH)
        reader.execute("BEGIN")
        reader.execute("SELECT COUNT(*) FROM critical_captures").fetchone()      # a page reading the old snapshot
        with mock.patch("time.sleep"):                                            # no real waiting in the test
            capture_store.delete_image(capture_id, "deleted_on_request")
        key = os.path.normcase(os.path.abspath(config.DATABASE_PATH))
        self.assertIn(key, db.WAL_CLEAN_PENDING)                                  # not silently ignored
        reader.rollback()
        reader.close()
        self.assertEqual(db.retry_wal_cleanup(), [])                              # the next try empties it
        self.assertEqual(self.files_contain(stored[:64]), [])

    def test_rollback_never_brings_a_deleted_photo_back(self):
        capture_id = self.capture()
        stored = self.encrypted_photo(capture_id)
        capture_store.delete_image(capture_id, "deleted_on_request")
        report = migrate_database.rollback(config.DATABASE_PATH, to=0)
        self.assertEqual(report["result"], "OK", report)
        with db.connect() as connection:
            row = connection.execute("SELECT image_enc, image_deleted_at FROM critical_captures WHERE id = ?",
                                     (capture_id,)).fetchone()
        self.assertIsNone(row["image_enc"])
        self.assertIsNotNone(row["image_deleted_at"])
        self.assertFalse(self.files_contain(stored[:64]))


if __name__ == "__main__":
    unittest.main()
