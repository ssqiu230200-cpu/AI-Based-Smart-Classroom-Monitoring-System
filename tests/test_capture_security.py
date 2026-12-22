# Tests for Step 2b of "Critical emotion capture": database security.
#  - every photo is encrypted before it reaches the database; the key lives only in .env and is never printed
#  - a lost key = photos unreadable, the numbers stay readable
#  - secure_delete + VACUUM: a deleted photo's bytes are gone from the database file
#  - foreign keys ON for capture connections; all times in UTC
#  - the audit log is append-only and its hash chain finds any change ("Check audit log" button)
#  - copies of the database (backup tool, English check) never contain photos
# Run from the project folder:  python -m unittest tests.test_capture_security -v

import contextlib
import io
import os
import sqlite3
import unittest
from unittest import mock

import config
from app import app
from core.demo import DemoEngine
from tests.test_capture_database import HEAD, TEACHER, FETCH, DatabaseTestCase
from tools.database.backup_database import backup
from web import capture_crypto, capture_store
from database import db
from web.security import login_limiter

# A recognisable "photo": if these bytes (or their encrypted form) are in the file, the photo is still there
PHOTO = os.urandom(6000)


class TestEncryption(DatabaseTestCase):
    def test_photo_is_encrypted_in_the_database(self):
        capture_id = self.capture()
        stored = self.raw("SELECT image_enc FROM critical_captures WHERE id = ?", (capture_id,))[0]["image_enc"]
        self.assertNotIn(b"pretend-jpeg", stored)
        self.assertEqual(capture_store.get_photo(capture_id)[:2], b"\xff\xd8")         # readable again in memory

    def test_key_is_not_in_the_database_file(self):
        self.capture()
        with open(config.DATABASE_PATH, "rb") as f:
            self.assertNotIn(os.environ["CAPTURE_KEY"].encode(), f.read())

    def test_lost_key_means_unreadable_photo_but_numbers_stay(self):
        from cryptography.fernet import Fernet
        capture_id = self.capture()
        with mock.patch.dict(os.environ, {"CAPTURE_KEY": Fernet.generate_key().decode()}):
            self.assertIsNone(capture_store.get_photo(capture_id))
        self.assertEqual(capture_store.get_capture(capture_id)["emotion"], "sad")


class TestKeyFile(DatabaseTestCase):
    def test_key_is_created_once_appended_to_env_and_never_printed(self):
        with open(config.ENV_PATH, "w", encoding="utf-8") as f:
            f.write("GEMINI_API_KEY=keep-me")                            # no newline at the end on purpose
        printed = io.StringIO()
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CAPTURE_KEY")
            with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(printed), \
                    self.assertNoLogs(level="DEBUG"):
                capture_crypto.ensure_key()
                key = os.environ["CAPTURE_KEY"]
                capture_crypto.ensure_key()                               # second time: nothing new
        with open(config.ENV_PATH, encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertIn("GEMINI_API_KEY=keep-me", lines)                     # the other secrets are untouched
        self.assertEqual([line for line in lines if line.startswith("CAPTURE_KEY=")], [f"CAPTURE_KEY={key}"])
        self.assertEqual(printed.getvalue(), "")


class TestSecureDelete(DatabaseTestCase):
    def file_bytes(self):
        with open(config.DATABASE_PATH, "rb") as f:
            return f.read()

    def test_deleted_photo_bytes_are_gone_from_the_file(self):
        capture_id = capture_store.add_capture(self.lesson, 1, self.teacher["id"], "S05", "sad", 0.8, 2, PHOTO, 7)
        stored = self.raw("SELECT image_enc FROM critical_captures WHERE id = ?", (capture_id,))[0]["image_enc"]
        piece = stored[100:160]                                   # a piece of the encrypted photo
        self.assertIn(piece, self.file_bytes())
        capture_store.delete_image(capture_id, "rejected")
        self.assertNotIn(piece, self.file_bytes())                 # secure_delete overwrote it at once
        capture_store.vacuum()
        self.assertNotIn(piece, self.file_bytes())
        self.assertEqual(capture_store.get_capture(capture_id)["status"], "rejected")     # numbers stay

    def test_foreign_keys_are_on(self):
        with self.assertRaises(sqlite3.IntegrityError):
            capture_store.add_capture(9999, 1, self.teacher["id"], "S01", "sad", 0.8, 2, PHOTO, 7)   # no such lesson

    def test_times_are_utc(self):
        row = capture_store.get_capture(self.capture())
        self.assertTrue(row["captured_at"].endswith("Z") and row["delete_after"].endswith("Z"))


class TestAuditLog(DatabaseTestCase):
    def add_three(self):
        capture_id = self.capture()
        for action in ("view", "accept", "view"):
            capture_store.add_audit(capture_id, self.teacher["id"], action, "127.0.0.1")
        return capture_id

    def test_chain_is_correct(self):
        self.add_three()
        self.assertEqual(capture_store.verify_audit_log(), {"ok": True, "checked": 3, "bad_id": None})
        rows = capture_store.audit_log()
        self.assertEqual(rows[0]["prev_hash"], capture_store.FIRST_HASH)
        self.assertEqual(rows[1]["prev_hash"], rows[0]["row_hash"])

    def test_rows_cannot_be_changed_or_deleted(self):
        self.add_three()
        for sql in ("UPDATE capture_audit_log SET action = 'reject' WHERE id = 2", "DELETE FROM capture_audit_log"):
            with self.assertRaises(sqlite3.IntegrityError, msg=sql):
                self.raw(sql)
        self.assertEqual(len(capture_store.audit_log()), 3)

    def test_change_around_the_triggers_is_found(self):
        self.add_three()
        with db.connect() as connection:                 # someone removes the lock and edits row 2
            connection.execute("DROP TRIGGER audit_no_update")
            connection.execute("UPDATE capture_audit_log SET action = 'reject' WHERE id = 2")
        self.assertEqual(capture_store.verify_audit_log(), {"ok": False, "checked": 1, "bad_id": 2})

    @mock.patch.object(config, "CAPTURE_CRITICAL", True)
    def test_check_button_head_of_department_only(self):
        self.add_three()
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        login_limiter.failures.clear()
        clients = {}
        for name, account in (("head", HEAD), ("teacher", TEACHER)):
            clients[name] = app.test_client()
            clients[name].post("/login", data=account)
        answer = clients["head"].post("/api/capture/audit/check", headers=FETCH).get_json()
        self.assertEqual(answer["message"], "Audit log OK: 3 entries checked, nothing was changed.")
        self.assertIn('id="capture-audit-check"', clients["head"].get("/settings").data.decode())
        self.assertEqual(clients["teacher"].post("/api/capture/audit/check", headers=FETCH).status_code, 403)
        self.assertNotIn('id="capture-audit-check"', clients["teacher"].get("/settings").data.decode())


class TestCopiesWithoutPhotos(DatabaseTestCase):
    def test_backup_tool_removes_the_photos_and_keeps_the_numbers(self):
        capture_store.add_capture(self.lesson, 1, self.teacher["id"], "S05", "sad", 0.8, 2, PHOTO, 7)
        stored = self.raw("SELECT image_enc FROM critical_captures")[0]["image_enc"]
        target = os.path.join(self.folder.name, "backup.db")
        with mock.patch.object(config, "REAL_DATABASE_PATH", config.DATABASE_PATH):
            backup(target)
        with open(target, "rb") as f:
            self.assertNotIn(stored[100:160], f.read())
        copy = sqlite3.connect(target)
        try:
            rows = copy.execute("SELECT emotion, image_enc FROM critical_captures").fetchall()
        finally:
            copy.close()
        self.assertEqual(rows, [("sad", None)])
        self.assertIsNotNone(capture_store.get_photo(1))             # the real database still has it

    def test_strip_photos_refuses_the_real_database(self):
        with mock.patch.object(config, "REAL_DATABASE_PATH", config.DATABASE_PATH):
            with self.assertRaises(ValueError):
                capture_store.strip_photos(config.DATABASE_PATH)

    def test_english_check_strips_its_copy(self):
        with open(os.path.join(config.BASE_DIR, "tools", "translations", "check_english_left.py"), encoding="utf-8") as f:
            source = f.read()
        # the photos must be removed BEFORE the copy is used as "the real database"
        self.assertLess(source.index("strip_photos(copy)"), source.index("REAL_DATABASE_PATH = copy"))


class TestOnlyParameterisedSql(unittest.TestCase):
    def test_no_values_glued_into_sql(self):
        """Only fixed table / column names are put into SQL text; values always go through '?'."""
        with open(os.path.join(config.BASE_DIR, "web", "capture_store.py"), encoding="utf-8") as f:
            source = f.read()
        for line in source.splitlines():
            if "execute(f" in line:
                self.assertTrue(any(name in line for name in ("{LIST_COLUMNS}", "{table}", "PRAGMA table_info")), line)
        self.assertNotIn("% (", source)
        self.assertNotIn(".format(", source)


if __name__ == "__main__":
    unittest.main()
