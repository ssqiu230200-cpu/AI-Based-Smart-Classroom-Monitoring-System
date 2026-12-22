# ============================================================
# SMART CLASSROOM - Database (SQLite, one file: smart_classroom.db)
# Stores NUMBERS and TEXT only - never images, video or face data.
#   users            teacher / administrator accounts (passwords stored as hashes)
#   classes          each teacher's classes (course code, name, room)
#   sessions         one row per lesson: teacher, class, start/end time
#   records          one row per second: how many students were High / Medium / Low
#   session_minutes  one row per minute: averages + emotion counts (for the weekly report)
#   session_summary  one row per finished lesson: averages for the weekly report
#   alerts           one row per low-engagement alert: times, %, counts, main emotion
#   insights         advice of the AI teaching assistant: time, type of advice, message
#   feedback         problems reported by teachers on the Settings & Help page
#   settings         the choices on the Settings page (threshold, trigger time, sound, camera)
#   login_events     sign-in log for security: time, email, success yes/no, computer address
#   alert_suggestions the 3 "What can I do?" suggestions shown for an alert (standard tips or AI text)
#   tip_feedback     "I tried this" / "Not useful": reaction time, engagement before and 3 minutes after
# ============================================================

import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime

from werkzeug.security import check_password_hash, generate_password_hash   # noqa: F401 (older hashes, tools)

from web import passwords

from database import migrations

import config

# Created automatically the first time the app starts. No password is written in the code: each account gets a
# RANDOM first password, printed once in the console at that first start (or taken from the environment variable
# below, if it is set). Change it after the first login (Settings & Help -> Account).
DEFAULT_ACCOUNTS = [
    {"name": "Demo Teacher", "email": "teacher@smartclassroom.local", "role": "Teacher",
     "password_env": "SMART_CLASSROOM_TEACHER_PASSWORD"},
    {"name": "Administrator", "email": "admin@smartclassroom.local", "role": "Administrator",
     "password_env": "SMART_CLASSROOM_ADMIN_PASSWORD"},
]
FIRST_PASSWORDS_KEY = "first_password_hashes"     # settings row: {email: hash of the first password} - hashes only
TEST_ACCOUNTS_FILE = os.path.join(config.BASE_DIR, "tests", "test_accounts.json")   # automated tests only


def first_run_password(account):
    """The first password of a default account: the environment variable if set; during automated tests the
    throwaway test password (tests/test_accounts.json, temporary test databases only); otherwise random."""
    import secrets
    from_env = os.environ.get(account["password_env"])
    if from_env:
        return from_env
    if config.RUNNING_TESTS and os.path.exists(TEST_ACCOUNTS_FILE):
        with open(TEST_ACCOUNTS_FILE, encoding="utf-8") as f:
            return json.load(f)[account["email"]]
    return secrets.token_urlsafe(12)

# Administrator = head of department. Viewer = read-only (e.g. the supervisor watching online):
# sees every page's numbers, but cannot start/stop lessons or change anything.
ROLES = ["Teacher", "Administrator", "Viewer"]
FEEDBACK_STATUSES = ["New", "Seen", "Fixed"]

# Settings page defaults (from config.py). "Reset to default" goes back to these.
DEFAULT_SETTINGS = {
    "threshold": config.ALERT_THRESHOLD,
    "trigger_seconds": config.ALERT_TRIGGER_SECONDS,
    "sound": config.ALERT_SOUND,
    "camera_source": config.CAMERA_SOURCE,      # camera number, video file path or "demo"
    "discreet": config.DISCREET_MESSAGES,       # banner shows only the tip (no low %)
    "students_informed": False,                 # ethics: the students were told about the monitoring
}


class ProductionDatabaseInTests(RuntimeError):
    """Raised when code running under the automated tests tries to open the real database."""


def check_database_allowed(path):
    """Hard guard (Phase 1): while the automated tests run, the real database files
    (config.PROTECTED_DATABASE_PATHS) may never be opened - stop with an error instead of writing."""
    if not (getattr(config, "RUNNING_TESTS", False) or os.environ.get(config.TEST_ENV_FLAG) == "1"):
        return
    target = os.path.normcase(os.path.realpath(path))
    for protected in config.PROTECTED_DATABASE_PATHS:
        if target == os.path.normcase(os.path.realpath(protected)):
            raise ProductionDatabaseInTests(
                f"Test isolation: refused to open the production database ({os.path.basename(path)}) during tests")


_shared = threading.local()        # the background writer's open transaction (database/db_writer.py), per thread


def open_connection(path=None):
    """A new connection with the Phase 1 settings (used by connect() and the background writer)."""
    path = path or config.DATABASE_PATH
    check_database_allowed(path)
    # Phase 1: wait up to DATABASE_BUSY_TIMEOUT_SECONDS for a short lock instead of failing at once,
    # and enforce the REFERENCES rules (e.g. a record must belong to a real lesson) on EVERY connection
    connection = sqlite3.connect(path, timeout=config.DATABASE_BUSY_TIMEOUT_SECONDS)
    connection.execute("PRAGMA foreign_keys = ON")
    # Phase 1 (3 Dec 2026): deleted bytes are overwritten with zeros on EVERY connection (not only capture ones)
    connection.execute("PRAGMA secure_delete = ON")
    connection.row_factory = sqlite3.Row          # rows behave like dictionaries: row["email"]
    return connection


@contextmanager
def connect():
    """Use as:  with connect() as db: ...
    Saves the changes at the end (or undoes them if there was an error) and always closes the file.
    Inside the background writer's batch (same thread) it uses the writer's open transaction instead, so the
    whole batch is saved together or not at all (see shared_transaction)."""
    shared = getattr(_shared, "connection", None)
    if shared is not None:
        yield shared
        return
    connection = open_connection()
    try:
        with connection:                          # commit on success, rollback on error
            yield connection
    finally:
        connection.close()


@contextmanager
def shared_transaction(connection):
    """Every connect() of this thread uses `connection` until the block ends (the caller commits / rolls back)."""
    _shared.connection = connection
    try:
        yield connection
    finally:
        _shared.connection = None


# Paths whose -wal file could not be emptied after a photo was deleted (a page was reading at that moment).
# Tried again by retry_wal_cleanup() (next deletion, daily clean-up, app start). Memory only, no photo data.
WAL_CLEAN_PENDING = set()


def truncate_wal(path=None, attempts=5):
    """WAL journal (Phase 1): copies every finished change into the database file and empties the -wal file.
    Called after a photo is deleted, so no old page holding the (encrypted) photo stays in the -wal file.
    Returns True when the -wal file was emptied. False = a page was being read the whole time (tried `attempts`
    times, ~3 s): the path is remembered in WAL_CLEAN_PENDING and emptied at the next retry_wal_cleanup()."""
    path = path or config.DATABASE_PATH
    check_database_allowed(path)
    for attempt in range(attempts):
        connection = sqlite3.connect(path, timeout=config.DATABASE_BUSY_TIMEOUT_SECONDS, isolation_level=None)
        try:
            busy = connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
        finally:
            connection.close()
        if not busy:
            WAL_CLEAN_PENDING.discard(os.path.normcase(os.path.abspath(path)))
            return True
        time.sleep(0.2 * (attempt + 1))
    WAL_CLEAN_PENDING.add(os.path.normcase(os.path.abspath(path)))
    print("Database: the -wal file could not be emptied now (a page is reading); it is tried again later.")
    return False


def retry_wal_cleanup():
    """Empties every -wal file that could not be emptied after a photo deletion. Returns the paths still pending."""
    for path in list(WAL_CLEAN_PENDING):
        if os.path.exists(path):
            truncate_wal(path)
        else:
            WAL_CLEAN_PENDING.discard(path)
    return sorted(WAL_CLEAN_PENDING)


TABLES = [
    """CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
        role TEXT NOT NULL, password_hash TEXT NOT NULL, created_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS classes (
        id INTEGER PRIMARY KEY AUTOINCREMENT, teacher_id INTEGER NOT NULL REFERENCES users(id),
        course_code TEXT NOT NULL, course_name TEXT NOT NULL, room TEXT NOT NULL DEFAULT '')""",
    """CREATE TABLE IF NOT EXISTS sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, class_name TEXT NOT NULL, demo INTEGER NOT NULL,
        started_at REAL NOT NULL, ended_at REAL)""",
    """CREATE TABLE IF NOT EXISTS records (
        session_id INTEGER NOT NULL REFERENCES sessions(id), time REAL NOT NULL, total INTEGER NOT NULL,
        high INTEGER NOT NULL, medium INTEGER NOT NULL, low INTEGER NOT NULL,
        engagement_pct REAL NOT NULL, low_share_pct REAL NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS session_minutes (
        session_id INTEGER NOT NULL REFERENCES sessions(id), time REAL NOT NULL,
        students_detected REAL NOT NULL, high_count REAL NOT NULL, medium_count REAL NOT NULL,
        low_count REAL NOT NULL, low_share REAL NOT NULL, engagement_pct REAL NOT NULL,
        emotions TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS session_summary (
        session_id INTEGER PRIMARY KEY REFERENCES sessions(id), teacher_id INTEGER, class_id INTEGER,
        started_at REAL NOT NULL, duration_minutes REAL NOT NULL, avg_students REAL NOT NULL,
        avg_engagement REAL NOT NULL, high_pct REAL NOT NULL, medium_pct REAL NOT NULL, low_pct REAL NOT NULL,
        emotion_totals TEXT NOT NULL, alerts_count INTEGER NOT NULL, longest_low_period REAL NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS alerts (
        session_id INTEGER NOT NULL REFERENCES sessions(id), number INTEGER NOT NULL,
        started_at REAL NOT NULL, fired_at REAL NOT NULL, ended_at REAL, peak_low_pct REAL NOT NULL,
        peak_at REAL NOT NULL, not_participating INTEGER NOT NULL, total INTEGER NOT NULL,
        main_emotion TEXT, PRIMARY KEY (session_id, number))""",
    """CREATE TABLE IF NOT EXISTS insights (
        session_id INTEGER NOT NULL REFERENCES sessions(id), time REAL NOT NULL,
        key TEXT NOT NULL, message TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS feedback (
        id INTEGER PRIMARY KEY AUTOINCREMENT, teacher_id INTEGER NOT NULL REFERENCES users(id),
        class_id INTEGER, problems TEXT NOT NULL, other_text TEXT NOT NULL DEFAULT '',
        details TEXT NOT NULL DEFAULT '', severity TEXT NOT NULL, created_at REAL NOT NULL,
        status TEXT NOT NULL DEFAULT 'New', camera_status TEXT, fps REAL, students_detected INTEGER)""",
    "CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    """CREATE TABLE IF NOT EXISTS alert_suggestions (
        session_id INTEGER NOT NULL REFERENCES sessions(id), alert_number INTEGER NOT NULL,
        time REAL NOT NULL, source TEXT NOT NULL, items TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS tip_feedback (
        session_id INTEGER NOT NULL REFERENCES sessions(id), alert_number INTEGER NOT NULL,
        tip_id TEXT NOT NULL, verdict TEXT NOT NULL, source TEXT NOT NULL, time REAL NOT NULL,
        reaction_seconds REAL, engagement_before REAL, low_share_before REAL,
        engagement_after REAL, low_share_after REAL)""",
    # Short texts made from the numbers (core/lesson_summary.py) - no names, no images
    """CREATE TABLE IF NOT EXISTS lesson_summaries (
        session_id INTEGER PRIMARY KEY REFERENCES sessions(id), source TEXT NOT NULL,
        summary TEXT NOT NULL, idea TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS weekly_sentences (
        week TEXT NOT NULL, teacher_id INTEGER NOT NULL, class_id INTEGER NOT NULL, numbers TEXT NOT NULL,
        sentence TEXT NOT NULL, created_at REAL NOT NULL, PRIMARY KEY (week, teacher_id, class_id))""",
    # Teaching-mode Coach messages (core/coach.py): kind, level, engagement %, tip id - no text about students
    """CREATE TABLE IF NOT EXISTS coach_messages (
        session_id INTEGER NOT NULL REFERENCES sessions(id), time REAL NOT NULL, kind TEXT NOT NULL,
        level TEXT, engagement INTEGER, tip_id TEXT, sound INTEGER NOT NULL)""",
    # Automatic 3-minute check after a Watch/Act message: did engagement get better? (numbers + tip id)
    """CREATE TABLE IF NOT EXISTS coach_checks (
        session_id INTEGER NOT NULL REFERENCES sessions(id), time REAL NOT NULL, message_time REAL NOT NULL,
        tip_id TEXT, answer TEXT NOT NULL, engagement_before REAL NOT NULL, engagement_after REAL NOT NULL,
        result TEXT NOT NULL)""",
    # Proof with real use: observer minutes vs alerts, and SUS answers (numbers + a short participant code)
    """CREATE TABLE IF NOT EXISTS real_class_checks (
        id INTEGER PRIMARY KEY AUTOINCREMENT, session_id INTEGER NOT NULL REFERENCES sessions(id),
        user_id INTEGER NOT NULL, created_at REAL NOT NULL, observed TEXT NOT NULL, observed_episodes INTEGER NOT NULL,
        alerts INTEGER NOT NULL, matches INTEGER NOT NULL, missed INTEGER NOT NULL, false_alerts INTEGER NOT NULL,
        caught_pct REAL, correct_alerts_pct REAL)""",
    """CREATE TABLE IF NOT EXISTS sus_answers (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, participant TEXT NOT NULL, role TEXT NOT NULL,
        answers TEXT NOT NULL, score REAL NOT NULL, created_at REAL NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS login_events (
        time REAL NOT NULL, email TEXT NOT NULL, success INTEGER NOT NULL, address TEXT NOT NULL)""",
    # Observer study (upgrade Step D): an observer's rating of one anonymous student + the system's two answers
    # at that moment (emotion_only and multi_cue). Short codes and levels only - no names, no pictures.
    """CREATE TABLE IF NOT EXISTS observer_ratings (
        id INTEGER PRIMARY KEY AUTOINCREMENT, session_id INTEGER NOT NULL REFERENCES sessions(id),
        user_id INTEGER, time REAL NOT NULL, round INTEGER NOT NULL,
        observer TEXT NOT NULL CHECK (observer IN ('O1', 'O2', 'O3')),
        anon_id TEXT NOT NULL CHECK (anon_id GLOB 'S[0-9][0-9]*'),
        rating TEXT NOT NULL CHECK (rating IN ('High', 'Medium', 'Low')),
        system_emotion_only TEXT CHECK (system_emotion_only IN ('High', 'Medium', 'Low')),
        system_multi_cue TEXT CHECK (system_multi_cue IN ('High', 'Medium', 'Low')),
        head TEXT CHECK (head IS NULL OR head IN ('facing', 'down', 'side')))""",
    # Instant feedback on Live Monitor (Part 1 B, core/instant_feedback.py): type, time, the class numbers
    # behind it (JSON) and the one tip shown - never anything about one student, never a photo
    """CREATE TABLE IF NOT EXISTS instant_alerts (
        session_id INTEGER NOT NULL REFERENCES sessions(id), time REAL NOT NULL, kind TEXT NOT NULL,
        numbers TEXT NOT NULL, tip TEXT, shown INTEGER NOT NULL)""",
    # Job 3 (2026-11-23): 👍 Useful / 👎 Not useful on an AI Coach tip - the tip (id + type from a fixed list),
    # the class situation, the answer and the class engagement 5 min before / after. Numbers + fixed words only.
    """CREATE TABLE IF NOT EXISTS coach_tip_feedback (
        id INTEGER PRIMARY KEY AUTOINCREMENT, session_id INTEGER NOT NULL REFERENCES sessions(id),
        time REAL NOT NULL, tip_id TEXT NOT NULL, tip_type TEXT NOT NULL, situation TEXT, level TEXT,
        answer TEXT NOT NULL CHECK (answer IN ('useful', 'not_useful')),
        engagement_before REAL, engagement_after REAL)""",
    "CREATE INDEX IF NOT EXISTS records_by_session ON records (session_id, time)",
    "CREATE INDEX IF NOT EXISTS minutes_by_session ON session_minutes (session_id, time)",
]

# Columns added after the first version: added to an existing database automatically
NEW_COLUMNS = [("sessions", "teacher_id", "INTEGER"), ("sessions", "class_id", "INTEGER"),
               ("records", "emotions", "TEXT"),          # count per emotion (from labels.json), as JSON text
               ("records", "activity", "TEXT"),          # lecture / group / quiz / video at that second
               ("session_minutes", "activity", "TEXT"),
               ("sessions", "students_informed", "INTEGER"),  # 1 = the teacher confirmed students were informed
               ("users", "language", "TEXT"),                 # en / ckb / ms - the teacher's dashboard language
               ("feedback", "reply", "TEXT"),                 # short answer of the head of department
               ("feedback", "replied_at", "REAL"),
               ("users", "students_informed", "INTEGER"),     # each user's own "Students were informed" (NULL = not set)
               # critical emotion capture: the head of department's per-class consent (1 = allowed, the default)
               ("classes", "capture_allowed", "INTEGER NOT NULL DEFAULT 1"),
               # explainable alerts (upgrade Step B): the reason numbers as JSON + the same reason as English text
               ("alerts", "why_numbers", "TEXT"),
               ("alerts", "why_text", "TEXT"),
               # Lesson report (Part 1 A): per minute also the head direction share, the Far share and the
               # faces without an emotion (all class numbers, averaged over the minute)
               ("session_minutes", "head", "TEXT"),           # {"facing": %, "down": %, "side": %} or NULL
               ("session_minutes", "far_share", "REAL"),      # % of the faces that were far from the camera
               ("session_minutes", "skipped", "TEXT"),        # {"dark": n, "turned": n, "far": n} faces / second
               # every Coach message and F9 answer with its text and (F9) its details as JSON numbers
               ("coach_messages", "headline", "TEXT"),
               ("coach_messages", "action", "TEXT"),
               ("coach_messages", "details", "TEXT"),
               # Job 6: learning states per minute, class % (estimated): {"distracted": %, "bored": %, "confused": %}
               ("session_minutes", "states", "TEXT")]


def is_project_database(path):
    """True only for the student's real database file (config.PROJECT_DATABASE_PATH), not for a copy that a tool
    or test made and pointed REAL_DATABASE_PATH at."""
    return os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(config.PROJECT_DATABASE_PATH))


def safety_copy_before_upgrade():
    """Phase 1: when the REAL database is still at an older schema version, a photo-free safety copy is made first
    (tools/migrate_database.safety_copy, in SmartClassroomProject_backups) - also when the dashboard itself
    upgrades it at start. A new / empty file or a copy needs none. Returns the copy's folder or None."""
    path = config.DATABASE_PATH
    if not is_project_database(path) or not os.path.exists(path) or os.path.getsize(path) == 0:
        return None
    check = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        has_tables = check.execute("SELECT 1 FROM sqlite_master WHERE name = 'sessions'").fetchone() is not None
        current = migrations.version(check)
    finally:
        check.close()
    if not has_tables or current >= migrations.SCHEMA_VERSION:
        return None
    from tools.database import migrate_database          # v1.4.4: tools\database\migrate_database.py
    copy = migrate_database.safety_copy(path)
    print(f"Database: safety copy before the upgrade to version {migrations.SCHEMA_VERSION}: {copy['folder']}")
    return copy["folder"]


def init_db():
    """Creates the tables (and adds new columns to an older database), the default accounts on
    first run, and a first class for the default teacher. Returns the accounts just created.
    Phase 1: also switches the file to WAL and brings the schema to the current version (database/migrations.py)."""
    check_database_allowed(config.DATABASE_PATH)
    safety_copy_before_upgrade()
    try:
        migrations.enable_wal(config.DATABASE_PATH, config.DATABASE_BUSY_TIMEOUT_SECONDS)
    except sqlite3.OperationalError as error:       # e.g. another program holds the file: keep the old journal
        print("Database: WAL could not be switched on now:", error)
    with connect() as db:
        for sql in TABLES:
            db.execute(sql)
        for table, column, kind in NEW_COLUMNS:
            existing = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
            if column not in existing:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        # Critical emotion capture: its 4 tables (web/capture_store.py; empty while the feature is off)
        from web import capture_store
        capture_store.init_tables(db)
        # Phase 1: schema version (unique keys + indexes), in this same transaction: all or nothing.
        # Stops with MigrationConflict if old rows have duplicates - nothing is deleted to make it fit.
        migrations.apply(db)
    # Phase 1 background writer: writes that could not be saved last time (database locked / queue full) are
    # written now, BEFORE interrupted lessons are closed - only by the dashboard or when no dashboard runs
    if recovery_allowed()[0]:
        from database import pending_writes
        waiting = pending_writes.replay()
        if waiting["replayed"] or waiting["still_waiting"]:
            print(f"Database: {waiting['replayed']} waiting write(s) saved now, {waiting['still_waiting']} still waiting.")
        if waiting["still_waiting"]:
            pending_writes.mark_waiting_as_gaps()       # labelled 'write_failed' in the database, never hidden
    with connect() as db:
        close_unfinished_sessions(db)
        # 2026-11-24: one-time migration - a password ever stored as plain text becomes a bcrypt hash
        # (the same password keeps working; does nothing when every password is already hashed)
        passwords.migrate_plain_text(db)
        first_run = db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    created = []
    if first_run:
        first_hashes = {}
        for account in DEFAULT_ACCOUNTS:
            password = first_run_password(account)
            user_id = create_user(account["name"], account["email"], password, account["role"])
            first_hashes[account["email"]] = get_user(user_id)["password_hash"]
            created.append({"name": account["name"], "email": account["email"], "role": account["role"],
                            "password": password})        # shown ONCE in the console by app.py, never saved
        with connect() as db:
            db.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                       (FIRST_PASSWORDS_KEY, json.dumps(first_hashes)))
    # The default teacher needs a class to start a lesson
    # (v1.4.3: only if NO class was ever made for this teacher - removing their class on the Manage page must not
    #  bring a new Demo Class back at the next start)
    teacher = get_user_by_email(DEFAULT_ACCOUNTS[0]["email"])
    if teacher and not first_classes_of(teacher["id"]):
        create_class(teacher["id"], "DEMO101", "Demo Class", "Room 1")
    return created


# ---------------- demo database ----------------

def in_demo_database():
    """True while the app works on the demo database (start_demo.bat / --demo)."""
    return os.path.abspath(config.DATABASE_PATH) == os.path.abspath(config.DEMO_DATABASE_PATH)


def prepare_demo_database():
    """Demo mode uses its own database, so the real one is never written to.
    The accounts, classes and settings are copied from the real database (same ids,
    so the same logins work); demo lessons and demo teachers stay in the demo database only."""
    real = config.REAL_DATABASE_PATH
    config.DATABASE_PATH = config.DEMO_DATABASE_PATH
    init_db()
    with connect() as db:
        db.execute("ATTACH DATABASE ? AS real", (real,))
        for table in ("users", "classes", "settings"):
            columns = ", ".join(row["name"] for row in db.execute(f"PRAGMA real.table_info({table})"))
            db.execute(f"INSERT OR REPLACE INTO main.{table} ({columns}) SELECT {columns} FROM real.{table}")
        # v1.4.3: which teacher may teach which class - the same as in the real database
        if db.execute("SELECT 1 FROM real.sqlite_master WHERE type = 'table' AND name = 'class_teachers'").fetchone():
            db.execute("DELETE FROM main.class_teachers")
            db.execute("INSERT INTO main.class_teachers (class_id, teacher_id, assigned_at) "
                       "SELECT class_id, teacher_id, assigned_at FROM real.class_teachers")
    # The real database was only read (ATTACH ends when the connection closes)


# ---------------- users ----------------

# v1.4.3: an iPad / iPhone keyboard (e.g. Kurdish or Arabic layout) can type characters that LOOK like the
# email but are different: Arabic-Indic digits (٧ for 7), a full-width ＠, an Arabic full stop, invisible
# direction marks or spaces. Safari then says "Enter an email address" and the sign-in never reaches the
# server. The page (static/js/email_field.js) and the server clean the text in the SAME way; the email rule
# itself is not weakened (VALID_EMAIL = the browser's own rule for type="email").
import re as _re
import unicodedata as _unicodedata

LOOK_ALIKE_DOTS = {"\u06d4": ".", "\u066b": ".", "\u3002": ".", "\uff0e": ".", "\u2024": "."}
VALID_EMAIL = _re.compile(r"^[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
                          r"(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*$")


def normal_email(text):
    """The email as the account stores it: look-alike characters made normal, invisible ones and spaces removed,
    small letters. 'Arzhen٧@Uni.edu ' -> 'arzhen7@uni.edu'."""
    text = _unicodedata.normalize("NFKC", str(text or ""))              # full-width ＠ ａ -> @ a
    out = []
    for ch in text:
        if ch in LOOK_ALIKE_DOTS:
            out.append(LOOK_ALIKE_DOTS[ch])
        elif _unicodedata.category(ch) == "Nd":                          # any digit (٧ ۷ ७ ...) -> 7
            out.append(str(_unicodedata.digit(ch)))
        elif ch.isspace() or _unicodedata.category(ch) in ("Cf", "Cc", "Zs"):  # spaces, zero-width, direction marks
            continue
        else:
            out.append(ch)
    return "".join(out).lower()


def valid_email(text):
    """True if the (already normal) email follows the same rule as the browser's email field."""
    return len(text) <= 120 and VALID_EMAIL.match(text) is not None


def create_user(name, email, password, role="Teacher"):
    if role not in ROLES:
        raise ValueError(f"Role must be one of {ROLES}")
    with connect() as db:
        cursor = db.execute(
            "INSERT INTO users (name, email, role, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
            (name.strip(), normal_email(email), role, passwords.hash_password(password),
             datetime.now().isoformat(timespec="seconds")),
        )
        return cursor.lastrowid


def set_language(user_id, language):
    """Saves the teacher's dashboard language (en / ckb / ms) in the account."""
    with connect() as db:
        db.execute("UPDATE users SET language = ? WHERE id = ?", (language, user_id))


def get_user(user_id):
    with connect() as db:
        return db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def get_user_by_email(email):
    with connect() as db:
        return db.execute("SELECT * FROM users WHERE email = ?", (normal_email(email),)).fetchone()


def list_users():
    """Every account that was not deleted (a deleted account is kept only for its old lessons and reports)."""
    with connect() as db:
        return db.execute("SELECT id, name, email, role, created_at FROM users WHERE deleted_at IS NULL "
                          "ORDER BY role DESC, name").fetchall()


def is_deleted(user):
    """v1.4.3: deleted on the Manage page - may not sign in, an open sign-in ends at the next request."""
    return user is not None and "deleted_at" in user.keys() and user["deleted_at"] is not None


def delete_account(user_id):
    """v1.4.3: deletes a Teacher or Viewer account WITHOUT deleting its history: the row stays (with its name) so
    old lessons and reports still show who taught them. The email is freed (replaced by a placeholder), the
    password becomes a random one nobody knows, and the class assignments are removed (the classes stay)."""
    import secrets
    with connect() as db:
        db.execute("UPDATE users SET deleted_at = ?, email = ?, password_hash = ? WHERE id = ?",
                   (time.time(), f"deleted-{int(user_id)}@deleted.invalid",
                    passwords.hash_password(secrets.token_urlsafe(32)), user_id))
        db.execute("DELETE FROM class_teachers WHERE teacher_id = ?", (user_id,))


def is_admin(user):
    return user is not None and user["role"] == "Administrator"


def is_viewer(user):
    """Read-only account: may look at everything, may not change anything."""
    return user is not None and user["role"] == "Viewer"


def check_login(email, password):
    """Returns the user if email + password are correct, otherwise None. The role comes from the stored account
    (the Login page has no role choice since 2026-11-24). An older hash (scrypt) is upgraded to bcrypt after a
    correct login - the SAME password, only stored in the new way."""
    user = get_user_by_email(email)
    if not user or is_deleted(user) or not passwords.verify(user["password_hash"], password):
        return None
    if passwords.needs_rehash(user["password_hash"]):
        with connect() as db:
            db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (passwords.hash_password(password), user["id"]))
        user = get_user(user["id"])
    return user


def change_password(user_id, new_password):
    with connect() as db:
        db.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                   (passwords.hash_password(new_password), user_id))


def update_account(user_id, name, email):
    """Changes name + email. Returns False if another account already uses that email."""
    email = normal_email(email)
    with connect() as db:
        taken = db.execute("SELECT id FROM users WHERE email = ? AND id != ?", (email, user_id)).fetchone()
        if taken:
            return False
        db.execute("UPDATE users SET name = ?, email = ? WHERE id = ?", (name.strip(), email, user_id))
    return True


def uses_default_password(user):
    """True while a default account still has the first password it was created with: its password hash is still
    the hash saved at the first start (settings row FIRST_PASSWORDS_KEY). A changed password = a new hash = False.
    No password is compared (nothing is written in the code), so this is instant for the warning banner."""
    if not any(a["email"] == user["email"] for a in DEFAULT_ACCOUNTS):
        return False
    with connect() as db:
        row = db.execute("SELECT value FROM settings WHERE key = ?", (FIRST_PASSWORDS_KEY,)).fetchone()
    first = json.loads(row["value"]).get(user["email"]) if row else None
    return first is not None and first == user["password_hash"]


def add_login_event(email, success, address):
    with connect() as db:
        db.execute("INSERT INTO login_events (time, email, success, address) VALUES (?, ?, ?, ?)",
                   (datetime.now().timestamp(), normal_email(email)[:120], int(success), address or "?"))


def recent_login_events(limit=20):
    with connect() as db:
        return db.execute("SELECT * FROM login_events ORDER BY time DESC LIMIT ?", (limit,)).fetchall()


# ---------------- classes ----------------

# v1.4.3: classes.teacher_id = the teacher who FIRST got the class (kept for history). Who may teach a class now
# is in class_teachers: one class can have several teachers, one teacher several classes.

def create_class(teacher_id, course_code, course_name, room="", capture_allowed=True):
    """capture_allowed=False (v1.4.3, Manage page): a NEW class starts with "Capture allowed" OFF - the head of
    department switches it on. (The first-run Demo Class keeps the old default.)"""
    with connect() as db:
        cursor = db.execute("INSERT INTO classes (teacher_id, course_code, course_name, room, capture_allowed) "
                            "VALUES (?, ?, ?, ?, ?)", (teacher_id, course_code.strip(), course_name.strip(),
                                                       room.strip(), int(bool(capture_allowed))))
        db.execute("INSERT OR IGNORE INTO class_teachers (class_id, teacher_id, assigned_at) VALUES (?, ?, ?)",
                   (cursor.lastrowid, teacher_id, time.time()))
        return cursor.lastrowid


def first_classes_of(teacher_id):
    """Classes that were first made for this teacher (classes.teacher_id), assigned now or not."""
    with connect() as db:
        return db.execute("SELECT id FROM classes WHERE teacher_id = ?", (teacher_id,)).fetchall()


CLASS_TEACHER_NAMES = ("(SELECT group_concat(name, ', ') FROM (SELECT u.name FROM class_teachers ct "
                       "JOIN users u ON u.id = ct.teacher_id WHERE ct.class_id = c.id AND u.deleted_at IS NULL "
                       "ORDER BY u.name))")


def list_classes(teacher_id=None):
    """All classes with their teachers' names (administrator), or only the classes ASSIGNED to one teacher.
    For one teacher, teacher_id in each row is THAT teacher: a lesson they start is saved under their name."""
    with connect() as db:
        if teacher_id is None:
            return db.execute(f"SELECT c.*, COALESCE({CLASS_TEACHER_NAMES}, '') AS teacher_name FROM classes c "
                              "ORDER BY c.course_code, c.id").fetchall()
        return db.execute("SELECT c.id, ct.teacher_id AS teacher_id, c.course_code, c.course_name, c.room, "
                          f"c.capture_allowed, COALESCE({CLASS_TEACHER_NAMES}, '') AS teacher_name "
                          "FROM class_teachers ct JOIN classes c ON c.id = ct.class_id "
                          "WHERE ct.teacher_id = ? ORDER BY c.course_code, c.id", (teacher_id,)).fetchall()


def get_class(class_id):
    with connect() as db:
        return db.execute("SELECT * FROM classes WHERE id = ?", (class_id,)).fetchone()


def find_class(course_code, except_id=None):
    """The class with this course code (capitals and spaces do not matter), to stop a second copy."""
    with connect() as db:
        return db.execute("SELECT * FROM classes WHERE lower(trim(course_code)) = lower(trim(?)) AND id != ?",
                          (course_code, except_id or 0)).fetchone()


def update_class(class_id, course_code, course_name, room=""):
    """Changes the class's code, name and room. Old lessons keep the name they were saved with."""
    with connect() as db:
        db.execute("UPDATE classes SET course_code = ?, course_name = ?, room = ? WHERE id = ?",
                   (course_code.strip(), course_name.strip(), room.strip(), class_id))


def assign_class(class_id, teacher_id):
    """This teacher may teach this class (nothing happens if they already may). True if newly assigned."""
    with connect() as db:
        cursor = db.execute("INSERT OR IGNORE INTO class_teachers (class_id, teacher_id, assigned_at) VALUES (?, ?, ?)",
                            (class_id, teacher_id, time.time()))
        return cursor.rowcount == 1


def unassign_class(class_id, teacher_id):
    """Removes only the assignment: the class, its lessons and reports stay. True if it was assigned."""
    with connect() as db:
        return db.execute("DELETE FROM class_teachers WHERE class_id = ? AND teacher_id = ?",
                          (class_id, teacher_id)).rowcount == 1


def class_teacher_links():
    """[(class_id, teacher_id)] of every assignment of an account that was not deleted (Manage page)."""
    with connect() as db:
        return [(r["class_id"], r["teacher_id"]) for r in db.execute(
            "SELECT ct.class_id, ct.teacher_id FROM class_teachers ct JOIN users u ON u.id = ct.teacher_id "
            "WHERE u.deleted_at IS NULL ORDER BY ct.class_id")]


def class_label(row):
    return f"{row['course_code']} · {row['course_name']}"


# ---------------- settings ----------------

def get_settings():
    """The saved settings, with defaults for anything not saved yet."""
    settings = dict(DEFAULT_SETTINGS)
    with connect() as db:
        saved = {row["key"]: json.loads(row["value"]) for row in db.execute("SELECT key, value FROM settings")}
    for key in settings:
        if key in saved:
            settings[key] = saved[key]
    if "camera_source" not in saved and "camera_index" in saved:      # older version saved only a number
        settings["camera_source"] = saved["camera_index"]
    return settings


def save_settings(settings):
    with connect() as db:
        for key, value in settings.items():
            db.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, json.dumps(value)))


# Critical emotion capture settings (head of department only): one row "capture" in the settings
# table, so the teacher's normal settings above are not changed at all.

def get_capture_settings():
    from core.capture_rules import DEFAULT_CAPTURE_SETTINGS
    settings = dict(DEFAULT_CAPTURE_SETTINGS)
    with connect() as db:
        row = db.execute("SELECT value FROM settings WHERE key = 'capture'").fetchone()
    if row:
        settings.update({k: v for k, v in json.loads(row["value"]).items() if k in settings})
    return settings


def students_informed_for(user):
    """This user's own "Students were informed" switch. Never set by this user -> the shared value of the
    settings table (how it worked before, so nothing changes until the user uses the switch)."""
    if user is None:
        return False
    with connect() as db:
        row = db.execute("SELECT students_informed FROM users WHERE id = ?", (user["id"],)).fetchone()
    if row is None or row["students_informed"] is None:
        return bool(get_settings()["students_informed"])
    return bool(row["students_informed"])


def set_students_informed(user_id, on):
    with connect() as db:
        db.execute("UPDATE users SET students_informed = ? WHERE id = ?", (int(bool(on)), user_id))


def class_capture_allowed(class_id):
    """The head of department's per-class consent switch "Capture allowed" (True for an unknown / no class
    only if the class exists - a lesson without a class never captures)."""
    if class_id is None:
        return False
    with connect() as db:
        row = db.execute("SELECT capture_allowed FROM classes WHERE id = ?", (class_id,)).fetchone()
    return bool(row and row["capture_allowed"])


def set_class_capture_allowed(class_id, allowed):
    """Returns False if there is no such class."""
    with connect() as db:
        cursor = db.execute("UPDATE classes SET capture_allowed = ? WHERE id = ?", (int(bool(allowed)), class_id))
        return cursor.rowcount == 1


def get_capture_switch():
    """The head of department's on/off switch for the critical emotion capture: True / False,
    or None if it was never used (then config.CAPTURE_CRITICAL decides)."""
    with connect() as db:
        row = db.execute("SELECT value FROM settings WHERE key = 'capture_enabled'").fetchone()
    return None if row is None else bool(json.loads(row["value"]))


def clear_lessons():
    """v1.3.0 "Delete demo data" (portable PRESENTATION database only - app.py checks that): deletes every lesson
    and every row that belongs to a lesson (all tables with a session_id column) and the weekly sentences made from
    them. Accounts, classes and settings stay. Returns the number of lessons deleted."""
    with connect() as c:
        lessons = c.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
        tables = [row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        for table in tables:
            columns = [row[1] for row in c.execute(f"PRAGMA table_info({table})")]
            if table != "sessions" and "session_id" in columns:
                c.execute(f"DELETE FROM {table}")
        if "weekly_sentences" in tables:
            c.execute("DELETE FROM weekly_sentences")
        c.execute("DELETE FROM sessions")
    return lessons


def get_lan_mode():
    """LAN mode (admin switch on the Health page): True = the dashboard also listens on the local network
    (0.0.0.0) at the NEXT start. Never saved = False (only this laptop)."""
    with connect() as db:
        row = db.execute("SELECT value FROM settings WHERE key = 'lan_mode'").fetchone()
    return bool(row and json.loads(row["value"]))


def save_lan_mode(on):
    with connect() as db:
        db.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('lan_mode', ?)", (json.dumps(bool(on)),))


def save_capture_switch(on):
    with connect() as db:
        db.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('capture_enabled', ?)", (json.dumps(bool(on)),))


def save_capture_settings(settings):
    with connect() as db:
        db.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('capture', ?)", (json.dumps(settings),))


# ---------------- sessions, records, alerts (numbers only) ----------------

def start_session(started_at, class_name, demo, teacher_id=None, class_id=None, students_informed=None,
                  interval_seconds=None):
    """Creates a session row (status 'running') and returns its id.
    interval_seconds: the length of the lesson's fixed observation intervals (None = not on the schedule)."""
    with connect() as db:
        cursor = db.execute("INSERT INTO sessions (class_name, demo, started_at, teacher_id, class_id, students_informed, "
                            "status, interval_seconds) VALUES (?, ?, ?, ?, ?, ?, 'running', ?)",
                            (class_name, int(demo), started_at, teacher_id, class_id,
                             None if students_informed is None else int(students_informed), interval_seconds))
        return cursor.lastrowid


def end_session(session_id, ended_at):
    """Normal Stop: the lesson is 'completed'. Only a lesson that is still open is changed (a second Stop or a
    late call can never move the end time of a lesson that was already closed)."""
    with connect() as db:
        db.execute("UPDATE sessions SET ended_at = ?, status = 'completed' WHERE id = ? AND ended_at IS NULL",
                   (ended_at, session_id))


RECORD_SQL = ("INSERT {verb} INTO records (session_id, time, total, high, medium, low, engagement_pct, low_share_pct, "
              "emotions, activity, interval_index, observed_at, quality) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)")


def record_values(session_id, record):
    return (session_id, record["time"], record["total"], record["high"], record["medium"], record["low"],
            record["engagement_pct"], record["low_share_pct"], json.dumps(record.get("emotion_counts", {})),
            record.get("activity", "lecture"), record.get("interval"), record.get("observed_at"), record.get("quality"))


def add_record(session_id, record, connection=None):
    """One second of class numbers (including how many faces showed each of the 7 emotions).
    Phase 1: a record of the fixed schedule carries its interval number, observation time and quality label.
    Such a record is saved at most ONCE per lesson and interval (INSERT OR IGNORE on the unique key): a retry after
    a database lock can never make a duplicate. Returns True if a new row was saved."""
    verb = "OR IGNORE" if record.get("interval") is not None else ""
    if connection is not None:
        return connection.execute(RECORD_SQL.format(verb=verb), record_values(session_id, record)).rowcount == 1
    with connect() as db:
        return db.execute(RECORD_SQL.format(verb=verb), record_values(session_id, record)).rowcount == 1


def add_gap(session_id, gap, detected_at=None, connection=None):
    """Intervals without an observation (Phase 1): first / last interval number and why. Never a value.
    Saved once per lesson and first interval (a retry changes nothing)."""
    values = (session_id, gap["first"], gap["last"], gap["reason"], detected_at or time.time())
    sql = ("INSERT OR IGNORE INTO observation_gaps (session_id, first_interval, last_interval, reason, detected_at) "
           "VALUES (?, ?, ?, ?, ?)")
    if connection is not None:
        connection.execute(sql, values)
        return
    with connect() as db:
        db.execute(sql, values)


def set_schedule(session_id, interval_seconds, expected_intervals):
    """At Stop: the lesson's interval length and how many complete intervals it had (for the coverage)."""
    with connect() as db:
        db.execute("UPDATE sessions SET interval_seconds = ?, expected_intervals = ? WHERE id = ?",
                   (interval_seconds, expected_intervals, session_id))


def get_gaps(session_id):
    with connect() as db:
        return db.execute("SELECT * FROM observation_gaps WHERE session_id = ? ORDER BY first_interval",
                          (session_id,)).fetchall()


def add_minute(session_id, minute):
    """One minute of class numbers (averages of the 60 seconds) for the weekly report."""
    with connect() as db:
        db.execute(
            "INSERT INTO session_minutes (session_id, time, students_detected, high_count, medium_count, "
            "low_count, low_share, engagement_pct, emotions, activity, head, far_share, skipped, states) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (session_id, minute["time"], minute["students_detected"], minute["high_count"],
             minute["medium_count"], minute["low_count"], minute["low_share"], minute["engagement_pct"],
             json.dumps(minute["emotions"]), minute.get("activity", "lecture"),
             json.dumps(minute["head"]) if minute.get("head") else None, minute.get("far_share"),
             json.dumps(minute["skipped"]) if minute.get("skipped") else None,
             json.dumps(minute["states"]) if minute.get("states") else None),
        )


def save_summary(session_id, summary):
    """The averages of a finished lesson (one row per lesson)."""
    with connect() as db:
        db.execute(
            "INSERT OR REPLACE INTO session_summary (session_id, teacher_id, class_id, started_at, "
            "duration_minutes, avg_students, avg_engagement, high_pct, medium_pct, low_pct, emotion_totals, "
            "alerts_count, longest_low_period) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (session_id, summary["teacher_id"], summary["class_id"], summary["started_at"],
             summary["duration_minutes"], summary["avg_students"], summary["avg_engagement"],
             summary["high_pct"], summary["medium_pct"], summary["low_pct"],
             json.dumps(summary["emotion_totals"]), summary["alerts_count"], summary["longest_low_period"]),
        )


def get_minutes(session_id):
    with connect() as db:
        return db.execute("SELECT * FROM session_minutes WHERE session_id = ? ORDER BY time", (session_id,)).fetchall()


def get_summary(session_id):
    with connect() as db:
        return db.execute("SELECT * FROM session_summary WHERE session_id = ?", (session_id,)).fetchone()


def summaries_between(start, end, teacher_id=None):
    """Finished lessons between two times (seconds), with teacher + class names."""
    sql = ("SELECT s.*, u.name AS teacher_name, c.course_code, c.course_name FROM session_summary s "
           "JOIN sessions ses ON ses.id = s.session_id "
           "LEFT JOIN users u ON u.id = s.teacher_id LEFT JOIN classes c ON c.id = s.class_id "
           "WHERE s.started_at >= ? AND s.started_at < ?")
    params = [start, end]
    if not in_demo_database():
        sql += " AND ses.demo = 0"          # simulated lessons never count in the real weekly report
    if teacher_id is not None:
        sql += " AND s.teacher_id = ?"
        params.append(teacher_id)
    with connect() as db:
        return db.execute(sql + " ORDER BY s.started_at", params).fetchall()


def save_alert(session_id, alert):
    """Inserts the alert, or updates it if it is already saved (its peak and end change over time)."""
    with connect() as db:
        db.execute(
            "INSERT OR REPLACE INTO alerts (session_id, number, started_at, fired_at, ended_at, peak_low_pct, "
            "peak_at, not_participating, total, main_emotion, why_numbers, why_text) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (session_id, alert["number"], alert["started_at"], alert["fired_at"], alert["ended_at"],
             alert["peak_low_pct"], alert["peak_at"], alert["not_participating"], alert["total"],
             alert["main_emotion"],
             json.dumps(alert["explain"]) if alert.get("explain") else None, alert.get("explain_text")),
        )


def save_insight(session_id, insight):
    """One piece of advice from the AI teaching assistant (about the whole class, never one student)."""
    with connect() as db:
        db.execute("INSERT INTO insights (session_id, time, key, message) VALUES (?, ?, ?, ?)",
                   (session_id, insight["time"], insight.get("saved_key", insight["key"]), insight["message"]))


def get_insights(session_id):
    with connect() as db:
        return db.execute("SELECT * FROM insights WHERE session_id = ? ORDER BY time", (session_id,)).fetchall()


def save_suggestions(session_id, data):
    with connect() as db:
        db.execute("INSERT INTO alert_suggestions (session_id, alert_number, time, source, items) VALUES (?, ?, ?, ?, ?)",
                   (session_id, data["alert_number"], data["time"], data["source"], json.dumps(data["items"])))


def latest_suggestions(session_id):
    """The last suggestions shown in a session (or None)."""
    with connect() as db:
        return db.execute("SELECT * FROM alert_suggestions WHERE session_id = ? ORDER BY time DESC LIMIT 1",
                          (session_id,)).fetchone()


def add_tip_feedback(session_id, entry):
    with connect() as db:
        db.execute(
            "INSERT INTO tip_feedback (session_id, alert_number, tip_id, verdict, source, time, reaction_seconds, "
            "engagement_before, low_share_before) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (session_id, entry["alert_number"], entry["tip_id"], entry["verdict"], entry["source"], entry["time"],
             entry["reaction_seconds"], entry["engagement_before"], entry["low_share_before"]))


def add_tip_result(session_id, result):
    """Engagement 3 minutes after "I tried this"."""
    with connect() as db:
        db.execute("UPDATE tip_feedback SET engagement_after = ?, low_share_after = ? "
                   "WHERE session_id = ? AND tip_id = ? AND time = ?",
                   (result["engagement_after"], result["low_share_after"], session_id, result["tip_id"],
                    result["time"]))


def get_tip_feedback(session_id):
    with connect() as db:
        return db.execute("SELECT * FROM tip_feedback WHERE session_id = ? ORDER BY time", (session_id,)).fetchall()


def save_lesson_summary(session_id, source, summary, idea):
    """The short summary of a finished lesson ("code" or "ai" made it)."""
    with connect() as db:
        db.execute("INSERT OR REPLACE INTO lesson_summaries (session_id, source, summary, idea) VALUES (?, ?, ?, ?)",
                   (session_id, source, summary, idea))


def get_lesson_summary(session_id):
    with connect() as db:
        return db.execute("SELECT * FROM lesson_summaries WHERE session_id = ?", (session_id,)).fetchone()


def save_weekly_sentence(week, teacher_id, class_id, numbers, sentence, created_at):
    with connect() as db:
        db.execute("INSERT OR REPLACE INTO weekly_sentences (week, teacher_id, class_id, numbers, sentence, created_at) "
                   "VALUES (?, ?, ?, ?, ?, ?)", (week, teacher_id, class_id, numbers, sentence, created_at))


def get_weekly_sentence(week, teacher_id, class_id):
    with connect() as db:
        return db.execute("SELECT * FROM weekly_sentences WHERE week = ? AND teacher_id = ? AND class_id = ?",
                          (week, teacher_id, class_id)).fetchone()


def save_coach_message(session_id, message):
    with connect() as db:
        db.execute("INSERT INTO coach_messages (session_id, time, kind, level, engagement, tip_id, sound, "
                   "headline, action, details) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (session_id, message["time"], message["kind"], message["level"], message["engagement"],
                    message["tip_id"], int(message["sound"]), message.get("headline"), message.get("action"),
                    json.dumps(message["details"]) if message.get("details") else None))


def get_coach_messages(session_id):
    with connect() as db:
        return db.execute("SELECT * FROM coach_messages WHERE session_id = ? ORDER BY time", (session_id,)).fetchall()


def save_instant_alert(session_id, alert):
    with connect() as db:
        db.execute("INSERT INTO instant_alerts (session_id, time, kind, numbers, tip, shown) VALUES (?, ?, ?, ?, ?, ?)",
                   (session_id, alert["time"], alert["kind"], json.dumps(alert["numbers"]), alert.get("tip"),
                    int(alert.get("shown", True))))


def get_instant_alerts(session_id):
    with connect() as db:
        return db.execute("SELECT * FROM instant_alerts WHERE session_id = ? ORDER BY time", (session_id,)).fetchall()


def save_coach_check(session_id, check):
    with connect() as db:
        db.execute("INSERT INTO coach_checks (session_id, time, message_time, tip_id, answer, engagement_before, "
                   "engagement_after, result) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   (session_id, check["time"], check["message_time"], check["tip_id"], check["answer"],
                    check["engagement_before"], check["engagement_after"], check["result"]))


def get_coach_checks(session_id):
    with connect() as db:
        return db.execute("SELECT * FROM coach_checks WHERE session_id = ? ORDER BY time", (session_id,)).fetchall()


def save_coach_tip_feedback(session_id, record):
    with connect() as db:
        db.execute("INSERT INTO coach_tip_feedback (session_id, time, tip_id, tip_type, situation, level, answer, "
                   "engagement_before, engagement_after) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (session_id, record["time"], record["tip_id"], record["tip_type"], record.get("situation"),
                    record.get("level"), record["answer"], record.get("engagement_before"),
                    record.get("engagement_after")))


def save_coach_tip_after(session_id, record):
    """The class engagement 5 min after a 👍/👎 answer (the row was saved at the answer)."""
    with connect() as db:
        db.execute("UPDATE coach_tip_feedback SET engagement_after = ? WHERE session_id = ? AND time = ? AND tip_id = ?",
                   (record.get("engagement_after"), session_id, record["time"], record["tip_id"]))


def coach_tip_scores(teacher_id, better_points=None):
    """{tip id: score} for THIS teacher's AI Coach tips: +1 Useful, -1 Not useful, +0.5 when Useful AND the class
    engagement was higher 5 min after ("after", not "because"). Real lessons only (demo database: all)."""
    better_points = config.COACH_BETTER_POINTS if better_points is None else better_points
    demo = "" if in_demo_database() else " AND s.demo = 0"
    scores = {}
    with connect() as db:
        for r in db.execute("SELECT f.tip_id, f.answer, f.engagement_before, f.engagement_after FROM coach_tip_feedback f "
                            "JOIN sessions s ON s.id = f.session_id WHERE s.teacher_id = ?" + demo, (teacher_id,)):
            score = 1 if r["answer"] == "useful" else -1
            if (r["answer"] == "useful" and r["engagement_after"] is not None and r["engagement_before"] is not None
                    and r["engagement_after"] - r["engagement_before"] >= better_points):
                score += 0.5
            scores[r["tip_id"]] = scores.get(r["tip_id"], 0) + score
    return scores


def coach_tip_summary(session_id):
    """'Most helpful tips' of one lesson: per tip the 👍 / 👎 counts and the average engagement change after."""
    with connect() as db:
        rows = db.execute("SELECT tip_id, tip_type, SUM(answer = 'useful') AS useful, SUM(answer = 'not_useful') AS "
                          "not_useful, AVG(engagement_after - engagement_before) AS change, COUNT(*) AS n "
                          "FROM coach_tip_feedback WHERE session_id = ? GROUP BY tip_id, tip_type", (session_id,)).fetchall()
    tips = [{"tip_id": r["tip_id"], "type": r["tip_type"], "useful": r["useful"], "not_useful": r["not_useful"],
             "change": round(r["change"], 1) if r["change"] is not None else None} for r in rows]
    return sorted(tips, key=lambda t: (-(t["useful"] - t["not_useful"]), -(t["change"] or 0)))


def working_tips(teacher_id, better_points=None):
    """Tip ids that helped THIS teacher before (best first): from the 3-minute checks and from
    'I tried this' with engagement before/after. A tip counts when it helped in at least half of its tries."""
    better_points = config.COACH_BETTER_POINTS if better_points is None else better_points
    demo = "" if in_demo_database() else " AND s.demo = 0"
    results = {}                                     # tip_id -> [better, tries]
    with connect() as db:
        rows = db.execute("SELECT c.tip_id, c.result = 'better' AS better FROM coach_checks c "
                          "JOIN sessions s ON s.id = c.session_id WHERE s.teacher_id = ? AND c.tip_id IS NOT NULL"
                          + demo, (teacher_id,)).fetchall()
        rows += db.execute("SELECT f.tip_id, f.engagement_after - f.engagement_before >= ? AS better "
                           "FROM tip_feedback f JOIN sessions s ON s.id = f.session_id WHERE s.teacher_id = ? "
                           "AND f.verdict = 'tried' AND f.engagement_after IS NOT NULL" + demo,
                           (better_points, teacher_id)).fetchall()
    for row in rows:
        counts = results.setdefault(row["tip_id"], [0, 0])
        counts[0] += int(row["better"])
        counts[1] += 1
    good = [(better / tries, better, tip) for tip, (better, tries) in results.items() if better and better / tries >= 0.5]
    return [tip for _, _, tip in sorted(good, reverse=True)]


def activity_minutes_between(start, end, teacher_id=None):
    """Per-minute engagement with the activity (for 'engagement per activity' in the weekly report)."""
    sql = ("SELECT s.teacher_id, s.class_id, m.activity, m.engagement_pct FROM session_minutes m "
           "JOIN sessions s ON s.id = m.session_id WHERE m.time >= ? AND m.time < ? AND m.students_detected > 0")
    params = [start, end]
    if not in_demo_database():
        sql += " AND s.demo = 0"
    if teacher_id is not None:
        sql += " AND s.teacher_id = ?"
        params.append(teacher_id)
    with connect() as db:
        return db.execute(sql, params).fetchall()


def save_real_check(session_id, user_id, observed, result):
    with connect() as db:
        return db.execute(
            "INSERT INTO real_class_checks (session_id, user_id, created_at, observed, observed_episodes, alerts, "
            "matches, missed, false_alerts, caught_pct, correct_alerts_pct) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (session_id, user_id, datetime.now().timestamp(), observed, result["observed_episodes"], result["alerts"],
             result["matches"], result["missed"], result["false_alerts"], result["caught_pct"],
             result["correct_alerts_pct"])).lastrowid


def list_real_checks(user_id=None):
    """Newest first. user_id: only the checks this user saved (None = all, for the administrator)."""
    sql = "SELECT * FROM real_class_checks" + (" WHERE user_id = ?" if user_id is not None else "")
    with connect() as db:
        return db.execute(sql + " ORDER BY created_at DESC", (user_id,) if user_id is not None else ()).fetchall()


def save_sus(user_id, participant, role, answers, score):
    with connect() as db:
        return db.execute("INSERT INTO sus_answers (user_id, participant, role, answers, score, created_at) "
                          "VALUES (?, ?, ?, ?, ?, ?)", (user_id, participant, role, json.dumps(answers), score,
                                                        datetime.now().timestamp())).lastrowid


def list_sus(user_id=None):
    sql = "SELECT * FROM sus_answers" + (" WHERE user_id = ?" if user_id is not None else "")
    with connect() as db:
        rows = db.execute(sql + " ORDER BY created_at DESC", (user_id,) if user_id is not None else ()).fetchall()
    return [{**dict(row), "answers": json.loads(row["answers"])} for row in rows]


def save_observer_rating(session_id, user_id, time, round_number, observer, anon_id, rating, system):
    """One observer rating (upgrade Step D). If the same observer rates the same student again in the same round,
    the newer rating replaces the older one (a correction)."""
    with connect() as db:
        db.execute("DELETE FROM observer_ratings WHERE session_id = ? AND round = ? AND observer = ? AND anon_id = ?",
                   (session_id, round_number, observer, anon_id))
        db.execute("INSERT INTO observer_ratings (session_id, user_id, time, round, observer, anon_id, rating, "
                   "system_emotion_only, system_multi_cue, head) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (session_id, user_id, time, round_number, observer, anon_id, rating,
                    system.get("emotion_only"), system.get("multi_cue"), system.get("head")))


def list_observer_ratings(session_ids=None):
    """All ratings (or only these lessons), oldest first."""
    sql, values = "SELECT * FROM observer_ratings", ()
    if session_ids is not None:
        ids = list(session_ids) or [-1]
        sql += f" WHERE session_id IN ({', '.join('?' for _ in ids)})"
        values = tuple(ids)
    with connect() as db:
        return [dict(row) for row in db.execute(sql + " ORDER BY time, id", values).fetchall()]


def recovery_allowed(database_path=None, quiet_seconds=None, db=None):
    """May unfinished lessons be closed now? (Phase 1, session reliability)
      - this process holds the dashboard lock (database/instance_lock.py): it IS the only dashboard -> yes
      - another program holds the lock (a dashboard is running a lesson) -> no, never
      - nobody holds it (a tool, or a dashboard started before this version, which has no lock): on the REAL
        database only lessons whose newest saved second is older than RECOVERY_QUIET_SECONDS (a lesson saving
        right now is left alone); copies and test databases: every unfinished lesson
    Returns (allowed, min_quiet_seconds): min_quiet_seconds = 0 when every unfinished lesson may be closed."""
    from database import instance_lock
    path = database_path or config.DATABASE_PATH
    if instance_lock.held(path):
        return True, 0
    if instance_lock.other_holder(path):
        return False, None
    if not is_project_database(path):
        return True, 0
    return True, config.RECOVERY_QUIET_SECONDS if quiet_seconds is None else quiet_seconds


def close_unfinished_sessions(db, now=None):
    """If the app was closed (or crashed) during a lesson, end that session (and its alerts) at the time of its
    last saved record, so nothing stays 'ongoing' forever. Phase 1: such a lesson is marked 'interrupted' (with
    recovered_at) - never 'completed' - and it is only done when recovery_allowed() says so. Every saved second
    is kept; the summary is worked out from them (add_missing_summaries). Returns the ids that were closed."""
    allowed, quiet = recovery_allowed()
    if not allowed:
        return []
    now = time.time() if now is None else now
    closed = []
    for session in db.execute("SELECT id, started_at FROM sessions WHERE ended_at IS NULL").fetchall():
        last = db.execute("SELECT MAX(time) FROM records WHERE session_id = ?", (session["id"],)).fetchone()[0]
        end = last or session["started_at"]
        if quiet and now - end < quiet:
            continue                          # saved a second just now: probably running in another program
        db.execute("UPDATE sessions SET ended_at = ?, status = 'interrupted', recovered_at = ? WHERE id = ?",
                   (end, now, session["id"]))
        db.execute("UPDATE alerts SET ended_at = ? WHERE session_id = ? AND ended_at IS NULL", (end, session["id"]))
        record_missing_intervals(db, session["id"], now)
        closed.append(session["id"])
    add_missing_summaries(db)
    return closed


def record_missing_intervals(db, session_id, now=None):
    """Interrupted lesson on the fixed schedule (Phase 1): every interval up to its newest saved one that has no
    record and no gap yet becomes a gap: 'write_failed' when it is still waiting in the background writer's
    pending-writes file (database/pending_writes.py), else 'missing' (e.g. lost in memory by a crash).
    expected_intervals = up to the newest saved interval (the real end of an interrupted lesson is not known, so
    the seconds after its last saved record are NOT counted - said in the results). Nothing is filled in."""
    row = db.execute("SELECT interval_seconds FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if row is None or not row["interval_seconds"]:
        return 0                                     # an older lesson: no schedule, nothing to work out
    have = {r[0] for r in db.execute("SELECT interval_index FROM records WHERE session_id = ? AND interval_index "
                                     "IS NOT NULL", (session_id,))}
    if not have:
        db.execute("UPDATE sessions SET expected_intervals = 0 WHERE id = ?", (session_id,))
        return 0
    expected = max(have) + 1
    explained = set()
    for g in db.execute("SELECT first_interval, last_interval FROM observation_gaps WHERE session_id = ?", (session_id,)):
        explained.update(range(g[0], g[1] + 1))
    from database import pending_writes
    failed = pending_writes.failed_intervals(session_id)      # still waiting in the writer's file
    missing = sorted(set(range(expected)) - have - explained)
    added = 0
    for reason in ("write_failed", "missing"):
        for first, last in _runs([k for k in missing if (k in failed) == (reason == "write_failed")]):
            add_gap(session_id, {"first": first, "last": last, "reason": reason}, now, connection=db)
            added += last - first + 1
    db.execute("UPDATE sessions SET expected_intervals = ? WHERE id = ?", (expected, session_id))
    return added


def _runs(numbers):
    """[1, 2, 3, 7, 8] -> [(1, 3), (7, 8)]"""
    runs = []
    for n in numbers:
        if runs and n == runs[-1][1] + 1:
            runs[-1] = (runs[-1][0], n)
        else:
            runs.append((n, n))
    return runs


def add_missing_summaries(db):
    """Job 2 (2026-11-23): a lesson that ended because the app was closed got NO summary, so it was missing from
    Records and its lesson report, while its captures were shown on Review captures. Its summary is now worked
    out from its per-second records (the same sums as web/history.py at Stop). Numbers only."""
    rows = db.execute("SELECT s.id, s.started_at, s.ended_at, s.teacher_id, s.class_id FROM sessions s "
                      "LEFT JOIN session_summary ss ON ss.session_id = s.id "
                      "WHERE s.ended_at IS NOT NULL AND ss.session_id IS NULL").fetchall()
    for s in rows:
        records = db.execute("SELECT total, high, medium, low, engagement_pct, emotions FROM records "
                             "WHERE session_id = ?", (s["id"],)).fetchall()
        if not records:
            continue                                         # nothing was measured: nothing to show
        faces = sum(r["total"] for r in records) or 1
        with_faces = [r for r in records if r["total"]]
        emotions = {}
        for r in records:
            for emotion, count in json.loads(r["emotions"] or "{}").items():
                emotions[emotion] = emotions.get(emotion, 0) + count
        alerts = db.execute("SELECT started_at, ended_at FROM alerts WHERE session_id = ?", (s["id"],)).fetchall()
        db.execute(
            "INSERT OR REPLACE INTO session_summary (session_id, teacher_id, class_id, started_at, duration_minutes, "
            "avg_students, avg_engagement, high_pct, medium_pct, low_pct, emotion_totals, alerts_count, "
            "longest_low_period) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (s["id"], s["teacher_id"], s["class_id"], s["started_at"], round((s["ended_at"] - s["started_at"]) / 60, 1),
             round(sum(r["total"] for r in records) / len(records), 1),
             round(sum(r["engagement_pct"] for r in with_faces) / len(with_faces), 1) if with_faces else 0,
             round(100 * sum(r["high"] for r in records) / faces, 1),
             round(100 * sum(r["medium"] for r in records) / faces, 1),
             round(100 * sum(r["low"] for r in records) / faces, 1),
             json.dumps(emotions), len(alerts),
             max([(a["ended_at"] or s["ended_at"]) - a["started_at"] for a in alerts], default=0)))


def list_sessions(limit=30, teacher_id=None):
    """Newest sessions first (for the dropdown on the Alerts page). teacher_id: only that teacher's."""
    sql = ("SELECT s.*, (SELECT COUNT(*) FROM alerts a WHERE a.session_id = s.id) AS alert_count FROM sessions s "
           "WHERE 1 = 1 "
           + ("AND s.demo = 0 " if not in_demo_database() else "")     # real database: real lessons only
           + ("AND s.teacher_id = ? " if teacher_id is not None else "")
           + "ORDER BY s.started_at DESC, s.id DESC LIMIT ?")
    params = (teacher_id, limit) if teacher_id is not None else (limit,)
    with connect() as db:
        return db.execute(sql, params).fetchall()


def get_session(session_id):
    with connect() as db:
        return db.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()


def get_records(session_id):
    with connect() as db:
        return db.execute("SELECT * FROM records WHERE session_id = ? ORDER BY time", (session_id,)).fetchall()


def get_alerts(session_id):
    with connect() as db:
        return db.execute("SELECT * FROM alerts WHERE session_id = ? ORDER BY number", (session_id,)).fetchall()


# ---------------- feedback ----------------

def add_feedback(teacher_id, class_id, problems, other_text, details, severity, camera_status, fps,
                 students_detected, created_at=None):
    with connect() as db:
        cursor = db.execute(
            "INSERT INTO feedback (teacher_id, class_id, problems, other_text, details, severity, created_at, "
            "status, camera_status, fps, students_detected) VALUES (?, ?, ?, ?, ?, ?, ?, 'New', ?, ?, ?)",
            (teacher_id, class_id, json.dumps(problems), other_text, details, severity,
             created_at or datetime.now().timestamp(), camera_status, fps, students_detected),
        )
        return cursor.lastrowid


def list_feedback(teacher_id=None, limit=50, start=None, end=None):
    """Newest first. teacher_id: only that teacher's reports. start/end: only between these times."""
    sql = ("SELECT f.*, u.name AS teacher_name, c.course_code, c.course_name FROM feedback f "
           "JOIN users u ON u.id = f.teacher_id LEFT JOIN classes c ON c.id = f.class_id WHERE 1 = 1")
    params = []
    if teacher_id is not None:
        sql += " AND f.teacher_id = ?"
        params.append(teacher_id)
    if start is not None:
        sql += " AND f.created_at >= ? AND f.created_at < ?"
        params += [start, end]
    with connect() as db:
        return db.execute(sql + " ORDER BY f.created_at DESC LIMIT ?", params + [limit]).fetchall()


def set_feedback_status(feedback_id, status):
    if status not in FEEDBACK_STATUSES:
        raise ValueError(f"Status must be one of {FEEDBACK_STATUSES}")
    with connect() as db:
        return db.execute("UPDATE feedback SET status = ? WHERE id = ?", (status, feedback_id)).rowcount == 1


FEEDBACK_REPLY_MAX = 300           # characters


def set_feedback_reply(feedback_id, reply):
    """The head of department's short answer to the teacher (empty text removes it)."""
    reply = reply.strip()[:FEEDBACK_REPLY_MAX]
    with connect() as db:
        return db.execute("UPDATE feedback SET reply = ?, replied_at = ? WHERE id = ?",
                          (reply, datetime.now().timestamp() if reply else None, feedback_id)).rowcount == 1


def count_feedback():
    """How many reports are New / Seen / Fixed, e.g. {"New": 2, "Seen": 1, "Fixed": 4}."""
    with connect() as db:
        rows = db.execute("SELECT status, COUNT(*) AS n FROM feedback GROUP BY status").fetchall()
    counts = {status: 0 for status in FEEDBACK_STATUSES}
    counts.update({row["status"]: row["n"] for row in rows})
    return counts
