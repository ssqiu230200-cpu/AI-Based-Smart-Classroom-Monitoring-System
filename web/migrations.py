# ============================================================
# SMART CLASSROOM - Database schema versions (Phase 1, Dec 2026)
# The version number is kept inside the database file (PRAGMA user_version).
#   version 0  the database as it was until 1 Dec 2026
#   version 1  WAL journal, unique key (one minute row per lesson and minute), extra indexes for the pages,
#              and the table schema_migrations (what was applied, when)
# Every step only ADDS (indexes, one small table). No row is changed or deleted, so every lesson,
# summary and Chapter 4 number stays exactly as it was. Running it again changes nothing.
# Used by db.init_db() (every start) and by tools/migrate_database.py (backup + checks + rollback).
# ============================================================

import json
import sqlite3
import time

SCHEMA_VERSION = 1

# Unique keys: added only when the existing data has no duplicates (never deletes a row to make it fit)
# (records get their unique key in a later step, on the lesson + per-second interval number: today two
#  records may share the same time stamp - an existing test relies on that - so a key on the time is not used)
UNIQUE_INDEXES = [
    ("minutes_unique_time", "session_minutes", ("session_id", "time")),
]
# Plain indexes for the lesson pages, reports and alerts (speed only, no effect on the data)
INDEXES = [
    ("sessions_by_teacher", "sessions", ("teacher_id", "started_at")),
    ("sessions_by_class", "sessions", ("class_id", "started_at")),
    ("classes_by_teacher", "classes", ("teacher_id",)),
    ("instant_alerts_by_session", "instant_alerts", ("session_id", "time")),
    ("coach_messages_by_session", "coach_messages", ("session_id", "time")),
    ("insights_by_session", "insights", ("session_id", "time")),
    ("alert_suggestions_by_session", "alert_suggestions", ("session_id", "alert_number")),
    ("tip_feedback_by_session", "tip_feedback", ("session_id",)),
    ("coach_checks_by_session", "coach_checks", ("session_id",)),
]
MIGRATIONS_TABLE = """CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY, applied_at REAL NOT NULL, description TEXT NOT NULL, details TEXT)"""
DESCRIPTION_V1 = "WAL journal, unique key session_minutes (session_id, time), page indexes, schema_migrations"


class MigrationConflict(RuntimeError):
    """The existing data does not fit a new rule (e.g. duplicate rows). Nothing was changed."""


def version(connection):
    return connection.execute("PRAGMA user_version").fetchone()[0]


def _table_exists(connection, table):
    return connection.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone() is not None


def conflicts(connection):
    """Checks the existing data BEFORE new rules are added (read only).
    Returns {"duplicates": {index: number of duplicate groups}, "foreign_key_violations": n} - all 0 = safe."""
    duplicates = {}
    for name, table, columns in UNIQUE_INDEXES:
        if _table_exists(connection, table):
            cols = ", ".join(columns)
            duplicates[name] = connection.execute(
                f"SELECT COUNT(*) FROM (SELECT {cols} FROM {table} GROUP BY {cols} HAVING COUNT(*) > 1)").fetchone()[0]
    return {"duplicates": duplicates,
            "foreign_key_violations": len(connection.execute("PRAGMA foreign_key_check").fetchall())}


def enable_wal(path, timeout):
    """WAL journal: readers (dashboard pages) no longer block the per-second writes and the other way round.
    Stored in the file, so it is done once. Needs no other open transaction; returns the journal mode now."""
    connection = sqlite3.connect(path, timeout=timeout, isolation_level=None)
    try:
        return connection.execute("PRAGMA journal_mode = WAL").fetchone()[0]
    finally:
        connection.close()


def apply(connection):
    """Brings the schema to SCHEMA_VERSION inside the caller's transaction. Safe to run any number of times.
    Raises MigrationConflict (and changes nothing) if existing rows would break a new unique key."""
    # Python's sqlite3 does not start a transaction before CREATE statements by itself: start one here,
    # so every step below is saved together or (after an error) not at all - never half a migration
    if not connection.in_transaction:
        connection.execute("BEGIN IMMEDIATE")
    current = version(connection)
    if current < 1:
        found = conflicts(connection)
        if any(found["duplicates"].values()):
            raise MigrationConflict(f"Duplicate rows found, migration not applied: {found['duplicates']}")
    connection.execute(MIGRATIONS_TABLE)
    for name, table, columns in UNIQUE_INDEXES:
        connection.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS {name} ON {table} ({', '.join(columns)})")
    for name, table, columns in INDEXES:
        if _table_exists(connection, table):
            connection.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({', '.join(columns)})")
    if current < 1:
        connection.execute("INSERT OR IGNORE INTO schema_migrations (version, applied_at, description, details) "
                           "VALUES (1, ?, ?, ?)", (time.time(), DESCRIPTION_V1,
                                                   json.dumps({"from_version": current})))
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    return version(connection)
