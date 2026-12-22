# Tests for the v1.3.0 folder layout (FOLDER_MAP.md):
#  - models, training scripts, launchers and early prototypes are in their own folders
#  - config points at models\ and data\
#  - app.move_old_databases moves an old database into data\ without changing it, and never while another
#    dashboard still holds the old database
# Run from the project folder:  python -m unittest tests.test_folder_layout -v

import os
import sqlite3
import tempfile
import unittest
from unittest import mock

import config
from tests import PORTABLE_EDITION
from database import instance_lock

ROOT = config.BASE_DIR


class TestFolders(unittest.TestCase):
    def test_config_points_at_the_new_folders(self):
        self.assertEqual(config.MODELS_DIR, os.path.join(ROOT, "models"))
        self.assertEqual(config.DATA_DIR, os.path.join(ROOT, "data"))
        for path in (config.LABELS_PATH, config.YUNET_PATH, config.HAAR_PATH, config.MODEL_PATH, config.V4_MODEL_PATH):
            self.assertEqual(os.path.dirname(path), config.MODELS_DIR, path)

    def test_no_model_or_script_left_in_the_project_folder(self):
        loose = [name for name in os.listdir(ROOT)
                 if name.endswith((".keras", ".onnx", ".xml")) or name.startswith(("train_", "evaluate_"))
                 or (name.endswith(".bat") and os.path.isfile(os.path.join(ROOT, name)))]
        if PORTABLE_EDITION:                        # the portable root has its own 4 launchers (README_FIRST.txt)
            loose = [n for n in loose if n not in ("START_SMART_CLASSROOM.bat", "START_PRESENTATION_LAN.bat",
                                                   "OPEN_IN_VSCODE.bat", "CHECK_SYSTEM.bat",
                                                   "START_SYSTEM.bat", "STOP_SYSTEM.bat")]   # v1.4.4 teacher ZIP
        self.assertEqual(loose, [])

    def test_tracked_files_are_in_their_folders(self):
        for path in ("models/labels.json", "models/haarcascade_frontalface_default.xml", "training/train_model_v3.py",
                     "training/train_model_v6b.py", "evaluation/evaluate_model.py", "scripts/start_camera.bat",
                     "scripts/open_dashboard.bat", "archive/early_prototypes/webcam_emotion.py",
                     "FOLDER_MAP.md", "CODE_TOUR.md",
                     # v1.3.1: one folder per kind of file
                     "templates/live_monitor.html", "static/css/common.css", "static/js/live_monitor.js",
                     "static/js/common.js", "models/classifier.py", "models/detector.py", "database/db.py",
                     "database/migrations.py", "archive/unused_pages/camera_setup.html"):
            if PORTABLE_EDITION and path.startswith("scripts/"):
                continue                            # scripts\ uses the development venv: not in the portable edition
            self.assertTrue(os.path.exists(os.path.join(ROOT, path)), path)

    def test_each_page_has_one_name(self):
        """v1.3.1: a page's HTML, CSS and JS share one name (shared files: common.css / common.js)."""
        for page, css, js in (("live_monitor", False, True), ("live_class", True, True), ("system_health", True, True),
                              ("ai_model", False, True), ("manage_teachers", False, True), ("setup", False, True)):
            self.assertTrue(os.path.exists(os.path.join(ROOT, "templates", page + ".html")), page)
            if css:
                self.assertTrue(os.path.exists(os.path.join(ROOT, "static", "css", page + ".css")), page)
            if js:
                self.assertTrue(os.path.exists(os.path.join(ROOT, "static", "js", page + ".js")), page)
        for old in (("web", "templates"), ("web", "static"), ("web", "db.py"), ("core", "classifier.py")):
            self.assertFalse(os.path.exists(os.path.join(ROOT, *old)), old)

    def test_tools_are_in_topic_folders(self):
        """v1.4.4: the scripts of tools\\ are in one folder per topic - none left loose in tools\\ itself."""
        tools = os.path.join(ROOT, "tools")
        loose = [n for n in os.listdir(tools) if os.path.isfile(os.path.join(tools, n)) and n != "README.md"]
        self.assertEqual(loose, [])
        for folder, example in (("camera", "synthetic_classroom.py"), ("speed", "benchmark_fps.py"), ("models", "gradcam.py"),
                                ("datasets", "prepare_ferplus.py"), ("evaluation", "alert_test.py"),
                                ("dashboard", "make_code_index.py"), ("database", "migrate_database.py"),
                                ("translations", "build_translations.py")):
            self.assertTrue(os.path.exists(os.path.join(tools, folder, example)), (folder, example))

    @unittest.skipIf(PORTABLE_EDITION, "scripts (venv launchers) is not part of the portable edition")
    def test_launchers_start_from_the_project_folder(self):
        for name in os.listdir(os.path.join(ROOT, "scripts")):
            if name.endswith(".bat"):
                with open(os.path.join(ROOT, "scripts", name), encoding="utf-8", errors="replace") as f:
                    text = f.read()
                self.assertIn('cd /d "%~dp0.."', text, name)


class TestVsCodeFiles(unittest.TestCase):
    """VS Code reads .vscode\\*.json as JSON with comments: a single backslash (e.g. "\\venv") is a broken escape."""

    def test_vscode_files_are_valid_json(self):
        import json
        import re
        folders = [os.path.join(ROOT, ".vscode"), os.path.join(ROOT, "maintenance", "portable_files", "workspace", ".vscode")]
        for folder in folders:
            for name in ("launch.json", "settings.json"):
                path = os.path.join(folder, name)
                if not os.path.exists(path):
                    continue
                with open(path, encoding="utf-8-sig") as f:
                    text = re.sub(r"(?m)^\s*//.*$", "", f.read())
                json.loads(re.sub(r",(\s*[}\]])", r"\1", text))           # raises on a broken escape
                with self.subTest(path=path):
                    self.assertIn("Run Smart Classroom", text) if name == "launch.json" else None


class TestMoveOldDatabases(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.old = os.path.join(self.folder.name, "smart_classroom.db")
        self.old_demo = os.path.join(self.folder.name, "demo_classroom.db")
        self.data = os.path.join(self.folder.name, "data")
        connection = sqlite3.connect(self.old)
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("CREATE TABLE sessions (id INTEGER PRIMARY KEY, name TEXT)")
        connection.executemany("INSERT INTO sessions (name) VALUES (?)", [("lesson",)] * 5)
        connection.commit()
        connection.close()
        names = ("LEGACY_DATABASE_PATH", "LEGACY_DEMO_DATABASE_PATH", "DATA_DIR", "DATABASE_PATH", "REAL_DATABASE_PATH",
                 "PROJECT_DATABASE_PATH", "DEMO_DATABASE_PATH", "RUNNING_TESTS")
        self.saved = {n: getattr(config, n) for n in names}
        config.LEGACY_DATABASE_PATH = config.DATABASE_PATH = config.REAL_DATABASE_PATH = self.old
        config.PROJECT_DATABASE_PATH = self.old
        config.LEGACY_DEMO_DATABASE_PATH = config.DEMO_DATABASE_PATH = self.old_demo
        config.DATA_DIR = self.data
        config.RUNNING_TESTS = False

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(config, name, value)
        self.folder.cleanup()

    def test_moves_the_database_unchanged(self):
        import app
        with mock.patch("builtins.print"):
            self.assertTrue(app.move_old_databases())
        new = os.path.join(self.data, "smart_classroom.db")
        self.assertFalse(os.path.exists(self.old))
        self.assertEqual(config.DATABASE_PATH, new)
        self.assertEqual(config.PROJECT_DATABASE_PATH, new)
        connection = sqlite3.connect(new)
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 5)
        connection.close()
        self.assertIsNone(app.move_old_databases())              # second start: nothing left to do

    def test_never_moves_while_another_dashboard_holds_it(self):
        import app
        self.assertTrue(instance_lock.acquire(self.old))
        try:
            with mock.patch.object(instance_lock, "acquire", return_value=False):
                self.assertFalse(app.move_old_databases())
        finally:
            instance_lock.release(self.old)
        self.assertTrue(os.path.exists(self.old))
        self.assertFalse(os.path.exists(os.path.join(self.data, "smart_classroom.db")))


if __name__ == "__main__":
    unittest.main()
