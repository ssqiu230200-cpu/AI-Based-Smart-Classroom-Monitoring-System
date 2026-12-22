# ============================================================
# SMART CLASSROOM - Database schema versions (Phase 1, Dec 2026)
# The version number is kept inside the database file (PRAGMA user_version).
#   version 0  the database as it was until 1 Dec 2026
#   version 1  WAL journal, unique key (one minute row per lesson and minute), extra indexes for the pages,
#              and the table schema_migrations (what was applied, when)
#   version 2  lesson status (session reliability): sessions.status = running / completed / interrupted and
#              sessions.recovered_at (when an interrupted lesson was closed by the recovery). Older lessons keep
#              NULL ("not recorded") - their rows are never rewritten.
#   version 3  fixed per-second schedule + observation quality (timer fix): records.interval_index (the
#              lesson's interval number), records.observed_at (when the camera took the frame), records.quality;
#              a UNIQUE key (session_id, interval_index) for records that HAVE an interval number (older records
#              keep NULL, so their rows - including two with the same time stamp - are untouched and still allowed);
#              sessions.interval_seconds + sessions.expected_intervals; table observation_gaps (intervals without
#              an observation and why - never filled with old values, never counted as 0 %).
#   version 4  teachers and classes (v1.4.3): table class_teachers (which teachers may teach which class - one
#              class can have several teachers, one teacher several classes), filled ONCE from the existing
#              classes.teacher_id (that column stays as the teacher who first got the class); users.deleted_at
#              (an account deleted on the Manage page: it cannot sign in, its lessons and reports are kept).
# Every step only ADDS (indexes, columns, small tables). No row is changed or deleted, so every lesson,
# summary and Chapter 4 number stays exactly as it was. Running it again changes nothing.
# Each step has a rollback (tools/database/migrate_database.py --rollback) that removes only what the step added.
# Used by db.init_db() (every start) and by tools/database/migrate_database.py (backup + checks + rollback).
# ============================================================

import json
import sqlite3
import time

SCHEMA_VERSION = 4

# ---- version 1 ----
# Unique keys: added only when the existing data has no duplicates (never deletes a row to make it fit)
# (records get their unique key on the lesson + per-second interval number in a later version: two records
#  may share the same time stamp - an existing test relies on that - so a key on the time is not used)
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

# ---- version 2 ----
SESSION_STATUSES = ("running", "completed", "interrupted")
V2_COLUMNS = [
    ("sessions", "status", "TEXT CHECK (status IS NULL OR status IN ('running', 'completed', 'interrupted'))"),
    ("sessions", "recovered_at", "REAL"),
]
DESCRIPTION_V2 = "lesson status: sessions.status (running / completed / interrupted) + sessions.recovered_at"

# ---- version 3 ----
RECORD_QUALITIES = ("valid", "no_faces", "insufficient", "low_confidence")
GAP_REASONS = ("camera_disconnected", "stale", "processing_delayed", "write_failed", "missing")
V3_COLUMNS = [
    ("records", "interval_index", "INTEGER"),
    ("records", "observed_at", "REAL"),
    ("records", "quality", "TEXT CHECK (quality IS NULL OR quality IN ("
     + ", ".join(f"'{q}'" for q in RECORD_QUALITIES) + "))"),
    ("sessions", "interval_seconds", "REAL"),
    ("sessions", "expected_intervals", "INTEGER"),
]
V3_INDEXES = [
    # one record per lesson and interval - only for records WITH an interval number (new lessons)
    ("records_unique_interval",
     "CREATE UNIQUE INDEX IF NOT EXISTS records_unique_interval ON records (session_id, interval_index) "
     "WHERE interval_index IS NOT NULL"),
]
V3_TABLES = [
    ("observation_gaps", """CREATE TABLE IF NOT EXISTS observation_gaps (
        session_id INTEGER NOT NULL REFERENCES sessions(id), first_interval INTEGER NOT NULL,
        last_interval INTEGER NOT NULL CHECK (last_interval >= first_interval),
        reason TEXT NOT NULL CHECK (reason IN (""" + ", ".join(f"'{r}'" for r in GAP_REASONS) + """)),
        detected_at REAL NOT NULL, PRIMARY KEY (session_id, first_interval))"""),
]
DESCRIPTION_V3 = ("per-second schedule + quality: records.interval_index / observed_at / quality, unique "
                  "(session_id, interval_index) for new records, sessions.interval_seconds / expected_intervals, "
                  "table observation_gaps")

# ---- version 4 ----
V4_COLUMNS = [("users", "deleted_at", "REAL")]
V4_TABLE = ("class_teachers", """CREATE TABLE IF NOT EXISTS class_teachers (
        class_id INTEGER NOT NULL REFERENCES classes(id), teacher_id INTEGER NOT NULL REFERENCES users(id),
        assigned_at REAL NOT NULL, PRIMARY KEY (class_id, teacher_id))""")
DESCRIPTION_V4 = ("teachers and classes: table class_teachers (filled once from classes.teacher_id), "
                  "users.deleted_at")

DESCRIPTIONS = {1: DESCRIPTION_V1, 2: DESCRIPTION_V2, 3: DESCRIPTION_V3, 4: DESCRIPTION_V4}
# What each version added (used by the rollback): columns, indexes, tables
ADDED = {
    1: {"columns": [], "indexes": [n for n, _, _ in UNIQUE_INDEXES + INDEXES], "tables": ["schema_migrations"]},
    2: {"columns": [(t, c) for t, c, _ in V2_COLUMNS], "indexes": [], "tables": []},
    3: {"columns": [(t, c) for t, c, _ in V3_COLUMNS], "indexes": [n for n, _ in V3_INDEXES],
        "tables": [n for n, _ in V3_TABLES]},
    4: {"columns": [(t, c) for t, c, _ in V4_COLUMNS], "indexes": ["class_teachers_by_teacher"],
        "tables": [V4_TABLE[0]]},
}


class MigrationConflict(RuntimeError):
    """The existing data does not fit a new rule (e.g. duplicate rows). Nothing was changed."""


def version(connection):
    return connection.execute("PRAGMA user_version").fetchone()[0]


def _table_exists(connection, table):
    return connection.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone() is not None


def _columns(connection, table):
    return {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}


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


def _step_1(connection):
    connection.execute(MIGRATIONS_TABLE)
    for name, table, columns in UNIQUE_INDEXES:
        connection.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS {name} ON {table} ({', '.join(columns)})")
    for name, table, columns in INDEXES:
        if _table_exists(connection, table):
            connection.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({', '.join(columns)})")


def _step_2(connection):
    for table, column, kind in V2_COLUMNS:
        if column not in _columns(connection, table):
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")


def _step_3(connection):
    for table, column, kind in V3_COLUMNS:
        if column not in _columns(connection, table):
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
    for _, sql in V3_INDEXES:
        connection.execute(sql)
    for _, sql in V3_TABLES:
        connection.execute(sql)
    connection.execute("CREATE INDEX IF NOT EXISTS gaps_by_session ON observation_gaps (session_id)")


def _step_4(connection):
    for table, column, kind in V4_COLUMNS:
        if column not in _columns(connection, table):
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
    if not _table_exists(connection, V4_TABLE[0]):
        connection.execute(V4_TABLE[1])
        # only when the table is new: every existing class keeps its teacher (a later removal is never undone)
        connection.execute("INSERT OR IGNORE INTO class_teachers (class_id, teacher_id, assigned_at) "
                           "SELECT id, teacher_id, ? FROM classes", (time.time(),))
    connection.execute("CREATE INDEX IF NOT EXISTS class_teachers_by_teacher ON class_teachers (teacher_id)")


ADDED[3]["indexes"].append("gaps_by_session")
STEPS = {1: _step_1, 2: _step_2, 3: _step_3, 4: _step_4}


def apply(connection, target=SCHEMA_VERSION):
    """Brings the schema to `target` inside the caller's transaction. Safe to run any number of times.
    Raises MigrationConflict (and changes nothing) if existing rows would break a new unique key."""
    # Python's sqlite3 does not start a transaction before CREATE / ALTER statements by itself: start one here,
    # so every step below is saved together or (after an error) not at all - never half a migration
    if not connection.in_transaction:
        connection.execute("BEGIN IMMEDIATE")
    current = version(connection)
    if current < 1:
        found = conflicts(connection)
        if any(found["duplicates"].values()):
            raise MigrationConflict(f"Duplicate rows found, migration not applied: {found['duplicates']}")
    for number in range(1, target + 1):
        STEPS[number](connection)              # every step is repeatable (IF NOT EXISTS / column check)
        if number > current:
            connection.execute("INSERT OR IGNORE INTO schema_migrations (version, applied_at, description, details) "
                               "VALUES (?, ?, ?, ?)", (number, time.time(), DESCRIPTIONS[number],
                                                       json.dumps({"from_version": current})))
    if current < target:
        connection.execute(f"PRAGMA user_version = {target}")
    return version(connection)


def rollback_step(connection, number):
    """Removes what version `number` added (inside the caller's transaction). Rows are kept; for an added
    column only that column's values go (they did not exist before the version)."""
    added = ADDED[number]
    for name in added["indexes"]:
        connection.execute(f"DROP INDEX IF EXISTS {name}")
    for table, column in added["columns"]:
        if _table_exists(connection, table) and column in _columns(connection, table):
            connection.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
    for table in added["tables"]:
        connection.execute(f"DROP TABLE IF EXISTS {table}")
    if number > 1 and _table_exists(connection, "schema_migrations"):
        connection.execute("DELETE FROM schema_migrations WHERE version = ?", (number,))
    connection.execute(f"PRAGMA user_version = {number - 1}")
