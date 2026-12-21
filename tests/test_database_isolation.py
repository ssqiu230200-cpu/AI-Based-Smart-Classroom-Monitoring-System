# Phase 1 (1 Dec 2026): the automated tests can never change the real database.
#  - while tests run, every database path in config.py points to a temporary folder
#  - hard guard: opening smart_classroom.db or demo_classroom.db during tests stops with an error
#  - clean-up order: a lesson still running at the end of a test is stopped (and saved) BEFORE the
#    test database is switched back, so the save cannot land in another database (the 27 Nov leak)
#  - the camera engine's background thread has stopped when the test is finished
# Run from the project folder:  python -m unittest tests.test_database_isolation -v

import hashlib
import io
import os
import sqlite3
import tempfile
import time
import unittest
from unittest import mock

import config
from web import capture_store
from database import db

PRODUCTION = os.path.join(config.BASE_DIR, "smart_classroom.db")
DEMO_PRODUCTION = os.path.join(config.BASE_DIR, "demo_classroom.db")
NEW_PRODUCTION = os.path.join(config.BASE_DIR, "data", "smart_classroom.db")          # v1.3.0 layout
NEW_DEMO_PRODUCTION = os.path.join(config.BASE_DIR, "data", "demo_classroom.db")


def fingerprint(path):
    """SHA-256 of the file (None if it does not exist)."""
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class TestPathsDuringTests(unittest.TestCase):
    def test_tests_are_detected(self):
        self.assertTrue(config.RUNNING_TESTS)
        self.assertEqual(os.environ.get(config.TEST_ENV_FLAG), "1")

    def test_runner_detection(self):
        self.assertTrue(config.started_by_test_runner("python -m unittest"))
        self.assertTrue(config.started_by_test_runner(r"C:\Python\Lib\site-packages\pytest\__main__.py"))
        self.assertTrue(config.started_by_test_runner(os.path.join(config.BASE_DIR, "tests", "test_live.py")))
        self.assertFalse(config.started_by_test_runner("app.py"))
        self.assertFalse(config.started_by_test_runner(os.path.join(config.BASE_DIR, "app.py")))
        self.assertFalse(config.started_by_test_runner(""))

    def test_protected_files_are_the_real_ones(self):
        protected = {os.path.normcase(os.path.abspath(p)) for p in config.PROTECTED_DATABASE_PATHS}
        # v1.3.0: the old place (project folder) AND the new place (data\) are both protected
        expected = {os.path.normcase(p) for p in (PRODUCTION, DEMO_PRODUCTION, NEW_PRODUCTION, NEW_DEMO_PRODUCTION)}
        self.assertEqual(protected, expected)

    def test_default_paths_point_to_a_temporary_folder(self):
        # the values the tests save and later "restore" are temporary files, not the real ones
        for path in (config.DATABASE_PATH, config.REAL_DATABASE_PATH, config.DEMO_DATABASE_PATH):
            self.assertNotEqual(os.path.dirname(os.path.abspath(path)), os.path.abspath(config.BASE_DIR))
            self.assertTrue(os.path.abspath(path).startswith(os.path.abspath(config.TEST_DATABASE_FOLDER)))


class TestHardGuard(unittest.TestCase):
    def setUp(self):
        self.before = (fingerprint(PRODUCTION), fingerprint(DEMO_PRODUCTION),
                       os.path.exists(PRODUCTION + "-journal"), os.path.exists(PRODUCTION + "-wal"))

    def tearDown(self):
        # nothing was created or changed next to the real files
        after = (fingerprint(PRODUCTION), fingerprint(DEMO_PRODUCTION),
                 os.path.exists(PRODUCTION + "-journal"), os.path.exists(PRODUCTION + "-wal"))
        self.assertEqual(after, self.before)

    def test_connect_refuses_the_real_database(self):
        forms = [PRODUCTION, PRODUCTION.upper(), os.path.join(config.BASE_DIR, "tests", "..", "smart_classroom.db"),
                 os.path.relpath(PRODUCTION), DEMO_PRODUCTION]
        for path in forms:
            with self.subTest(path=path), mock.patch.object(config, "DATABASE_PATH", path):
                with self.assertRaises(db.ProductionDatabaseInTests):
                    with db.connect():
                        pass

    def test_init_db_and_writes_refuse_the_real_database(self):
        with mock.patch.object(config, "DATABASE_PATH", PRODUCTION):
            with self.assertRaises(db.ProductionDatabaseInTests):
                db.init_db()
            with self.assertRaises(db.ProductionDatabaseInTests):
                db.add_record(1, {"time": time.time(), "total": 1, "high": 1, "medium": 0, "low": 0,
                                  "engagement_pct": 100.0, "low_share_pct": 0.0, "emotion_counts": {"happy": 1}})
            with self.assertRaises(db.ProductionDatabaseInTests):
                db.end_session(1, time.time())

    def test_vacuum_and_strip_refuse_the_real_database(self):
        with self.assertRaises(db.ProductionDatabaseInTests):
            capture_store.vacuum(PRODUCTION)
        with self.assertRaises(db.ProductionDatabaseInTests):
            capture_store.vacuum(DEMO_PRODUCTION)
        with self.assertRaises((db.ProductionDatabaseInTests, ValueError)):
            capture_store.strip_photos(PRODUCTION)

    def test_guard_is_off_outside_tests(self):
        with mock.patch.object(config, "RUNNING_TESTS", False), mock.patch.dict(os.environ, {config.TEST_ENV_FLAG: "0"}):
            db.check_database_allowed(PRODUCTION)          # no error: the real app may use its database

    def test_temporary_database_still_works(self):
        db.init_db()
        with db.connect() as connection:
            self.assertGreater(connection.execute("SELECT COUNT(*) FROM users").fetchone()[0], 0)


class TestCleanupOrder(unittest.TestCase):
    """Reproduces the 27 Nov leak with a stand-in 'real' database (a throwaway file)."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = config.DATABASE_PATH
        self.stand_in = os.path.join(self.folder.name, "stand_in_real.db")
        config.DATABASE_PATH = self.stand_in
        db.init_db()
        teacher = db.get_user_by_email("teacher@smartclassroom.local")
        for _ in range(4):                                  # lessons 1-4 exist, like in the real database
            sid = db.start_session(time.time() - 3600, "Old lesson", False, teacher["id"], 1, True)
            db.end_session(sid, time.time() - 1800)

    def tearDown(self):
        config.DATABASE_PATH = self.saved
        self.folder.cleanup()

    def snapshot(self):
        connection = sqlite3.connect(self.stand_in)
        try:
            return (connection.execute("SELECT * FROM sessions ORDER BY id").fetchall(),
                    connection.execute("SELECT * FROM session_summary ORDER BY session_id").fetchall(),
                    connection.execute("SELECT COUNT(*) FROM records").fetchone()[0])
        finally:
            connection.close()

    def run_inner(self, test_class):
        """Runs one test whose lesson is still running at the end (it is stopped by the clean-up)."""
        before_hash, before = fingerprint(self.stand_in), self.snapshot()
        result = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(test_class))
        self.assertTrue(result.wasSuccessful(), result.errors + result.failures)
        self.assertEqual(config.DATABASE_PATH, self.stand_in)        # the path was put back correctly
        return before_hash != fingerprint(self.stand_in) or before != self.snapshot(), test_class.engines

    def test_fixed_order_leaves_the_real_database_unchanged(self):
        from tests.test_capture_lesson_control import ControlTestCase

        class LessonLeftRunning(ControlTestCase):
            engines = []

            def test_start_and_leave_running(self):
                self.start(self.client(), capture=False)
                self.assertTrue(self.engine.running)
                LessonLeftRunning.engines.append(self.engine)

        changed, engines = self.run_inner(LessonLeftRunning)
        self.assertFalse(changed, "the stand-in real database was changed by the test clean-up")
        thread = getattr(engines[0], "thread", None)
        self.assertFalse(engines[0].running)                            # the lesson was stopped by the clean-up
        self.assertFalse(thread is not None and thread.is_alive())      # no background thread left writing

    def test_old_order_would_have_leaked(self):
        """Proves this test can see the leak: with the OLD order (database put back in tearDown,
        before the engine clean-up) the stand-in real database IS changed."""
        from tests.test_capture_lesson_control import ControlTestCase

        class OldOrder(ControlTestCase):
            engines = []

            def restore_database(self):
                pass                                                   # old code: nothing at clean-up time

            def tearDown(self):
                config.DATABASE_PATH = self.saved                      # old code: restored in tearDown
                self.folder.cleanup()

            def test_start_and_leave_running(self):
                self.start(self.client(), capture=False)
                OldOrder.engines.append(self.engine)

        changed, _ = self.run_inner(OldOrder)
        self.assertTrue(changed)


if __name__ == "__main__":
    unittest.main()
