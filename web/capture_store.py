# ============================================================
# SMART CLASSROOM - Critical emotion capture: the database part (Step 2 of the capture feature)
#
# The ONLY file that reads or writes the 4 capture tables (the "capture service").
# Same SQLite file as the rest (config.DATABASE_PATH, project folder - not inside static).
#
#   emotion_priority   emotion -> critical / normal (who changed it, when)
#   lesson_consent     per lesson: the teacher's "Students were informed" tick (no second consent box)
#   critical_captures  one row per captured critical moment: numbers + the encrypted face photo
#   capture_audit_log  who viewed / accepted / rejected / deleted which capture, when, from where
#
# Rules (also enforced by the database itself, see the CHECKs and triggers below):
#   - no names, no face recognition data, no full classroom frames - ever
#   - only critical-capable emotions (never happy / surprise / neutral)
#   - a photo is "deleted" by setting image_enc to NULL; the row with the numbers always stays
#   - all times are UTC text, e.g. 2026-11-05T09:14:03Z (sorts correctly as text)
#   - only parameterised SQL (?), never text glued into SQL
#
# Security (Step 2b):
#   - photos are encrypted (web/capture_crypto.py) before they are written here
#   - every connection here: foreign keys ON + secure_delete ON (deleted bytes are overwritten with zeros),
#     and vacuum() rebuilds the file after the clean-up so no old photo bytes stay anywhere in it
#   - the audit log is append-only (triggers refuse UPDATE / DELETE) and each row stores a hash of the
#     row before it (hash chain): verify_audit_log() finds any change made around the triggers
#   - copies of the database (backups, the English check) get their photos removed: strip_photos()
# ============================================================

import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import config
from core import capture_rules
from web import capture_crypto
from database import db

STATUSES = ("pending", "accepted", "rejected", "expired", "deleted_on_request")
# switch_on / switch_off = the head of department switched the whole feature on or off (no capture_id)
# class_on / class_off  = the head of department allowed / stopped capture for one class (class_id)
# calibrate / calibration_reset = a learned confidence limit changed (upgrade Step C) / the head of department reset them
ACTIONS = ("view", "accept", "reject", "delete_now", "auto_delete", "expire", "switch_on", "switch_off",
           "class_on", "class_off", "calibrate", "calibration_reset")
ACTION_CHECK = "action IN (" + ", ".join(f"'{a}'" for a in ACTIONS) + ")"     # fixed words, no outside text
# The largest encrypted photo accepted: a 320 x 320 face crop is far below this, a full camera frame is not
MAX_IMAGE_BYTES = 80_000

TABLES = [
    """CREATE TABLE IF NOT EXISTS emotion_priority (
        emotion TEXT PRIMARY KEY,
        level TEXT NOT NULL CHECK (level IN ('critical', 'normal')),
        updated_by INTEGER REFERENCES users(id),
        updated_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS lesson_consent (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lesson_id INTEGER NOT NULL UNIQUE REFERENCES sessions(id),
        teacher_id INTEGER REFERENCES users(id),
        students_informed INTEGER NOT NULL CHECK (students_informed IN (0, 1)),
        confirmed_at TEXT NOT NULL)""",
    f"""CREATE TABLE IF NOT EXISTS critical_captures (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lesson_id INTEGER NOT NULL REFERENCES sessions(id),
        class_id INTEGER REFERENCES classes(id),
        teacher_id INTEGER REFERENCES users(id),
        anon_id TEXT NOT NULL CHECK (anon_id GLOB 'S[0-9][0-9]*'),
        emotion TEXT NOT NULL CHECK (emotion IN ('sad', 'angry', 'fear', 'disgust')),
        confidence REAL NOT NULL CHECK (confidence BETWEEN 0 AND 1),
        severity INTEGER NOT NULL CHECK (severity BETWEEN 1 AND 3),
        captured_at TEXT NOT NULL,
        image_enc BLOB CHECK (image_enc IS NULL OR length(image_enc) <= {MAX_IMAGE_BYTES}),
        status TEXT NOT NULL DEFAULT 'pending'
            CHECK (status IN ('pending', 'accepted', 'rejected', 'expired', 'deleted_on_request')),
        reviewed_by INTEGER REFERENCES users(id),
        reviewed_at TEXT,
        delete_after TEXT NOT NULL,
        image_deleted_at TEXT)""",
    f"""CREATE TABLE IF NOT EXISTS capture_audit_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        capture_id INTEGER REFERENCES critical_captures(id),
        user_id INTEGER REFERENCES users(id),
        action TEXT NOT NULL CHECK ({ACTION_CHECK}),
        at TEXT NOT NULL,
        ip TEXT,
        prev_hash TEXT,
        row_hash TEXT,
        class_id INTEGER REFERENCES classes(id))""",
    # Proof of the automatic clean-up (Step 5): one row per run, numbers only
    """CREATE TABLE IF NOT EXISTS capture_cleanup_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ran_at TEXT NOT NULL,
        expired INTEGER NOT NULL,
        auto_deleted INTEGER NOT NULL,
        vacuumed INTEGER NOT NULL CHECK (vacuumed IN (0, 1)))""",
    # Learns from the lecturer (upgrade Step C): every change of a learned confidence limit, numbers only.
    # kind 'learned' = new limit from the Yes / No answers, 'reset' = the head of department went back to normal
    """CREATE TABLE IF NOT EXISTS capture_calibration (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        emotion TEXT NOT NULL CHECK (emotion IN ('sad', 'angry', 'fear', 'disgust')),
        kind TEXT NOT NULL CHECK (kind IN ('learned', 'reset')),
        old_limit REAL CHECK (old_limit IS NULL OR old_limit BETWEEN 0 AND 1),
        new_limit REAL CHECK (new_limit IS NULL OR new_limit BETWEEN 0 AND 1),
        reviews INTEGER NOT NULL,
        precision REAL CHECK (precision IS NULL OR precision BETWEEN 0 AND 1),
        reached INTEGER CHECK (reached IS NULL OR reached IN (0, 1)),
        changed_by INTEGER REFERENCES users(id),
        changed_at TEXT NOT NULL)""",
    # Part 2: learning from the teachers WITHOUT images - one row per Yes / No: the 7 probabilities, the
    # predicted emotion, the answer, the date and the class. Never a photo, never the anonymous ID.
    """CREATE TABLE IF NOT EXISTS capture_review_numbers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        reviewed_on TEXT NOT NULL,
        class_id INTEGER REFERENCES classes(id),
        emotion TEXT NOT NULL CHECK (emotion IN ('sad', 'angry', 'fear', 'disgust')),
        probabilities TEXT,
        answer TEXT NOT NULL CHECK (answer IN ('yes', 'no')))""",
]
RULES = [
    "CREATE INDEX IF NOT EXISTS captures_by_delete_after ON critical_captures (delete_after)",
    "CREATE INDEX IF NOT EXISTS captures_by_lesson ON critical_captures (lesson_id, status)",
    # The row with the numbers can never be removed (only the photo, by setting image_enc to NULL)
    """CREATE TRIGGER IF NOT EXISTS captures_keep_rows BEFORE DELETE ON critical_captures
        BEGIN SELECT RAISE(ABORT, 'capture rows are kept; only the photo can be deleted'); END""",
    # A deleted photo can never come back
    """CREATE TRIGGER IF NOT EXISTS captures_no_photo_after_delete BEFORE UPDATE OF image_enc ON critical_captures
        WHEN OLD.image_deleted_at IS NOT NULL AND NEW.image_enc IS NOT NULL
        BEGIN SELECT RAISE(ABORT, 'a deleted photo cannot be stored again'); END""",
    # Append-only audit log: rows can be added, never changed or removed
    """CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON capture_audit_log
        BEGIN SELECT RAISE(ABORT, 'the audit log cannot be changed'); END""",
    """CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON capture_audit_log
        BEGIN SELECT RAISE(ABORT, 'the audit log cannot be changed'); END""",
]
# Columns added after the first version of these tables (added to an existing database automatically)
NEW_COLUMNS = [("capture_audit_log", "prev_hash", "TEXT"), ("capture_audit_log", "row_hash", "TEXT"),
               # Accepted cases page: the head of department ticks "Feedback given" (1) - a number, no notes
               ("critical_captures", "feedback_given", "INTEGER NOT NULL DEFAULT 0"),
               # Step 5: the class alert that was active when the photo was taken (None = no alert)
               ("critical_captures", "alert_number", "INTEGER"),
               # Privacy update B2: 1 = the lecturer ticked "Capture critical emotions in this lesson"
               ("lesson_consent", "capture_chosen", "INTEGER NOT NULL DEFAULT 0"),
               # Consent update: the lesson's class and whether the head of department allowed capture for it
               ("lesson_consent", "class_id", "INTEGER"),
               ("lesson_consent", "class_allowed", "INTEGER NOT NULL DEFAULT 0"),
               # which class a class_on / class_off audit row is about
               ("capture_audit_log", "class_id", "INTEGER"),
               # Part 2: the 7 calibrated probabilities of the captured read (JSON numbers, for learning)
               ("critical_captures", "probabilities", "TEXT"),
               # Job 1 (2026-11-23): where the face was in the camera view, e.g. "front-left" (fixed words, no name)
               ("critical_captures", "position", "TEXT")]
# Job 2 (2026-11-23): ONE rule for "accepted case" on every page (Records, lesson report, Review, Evaluation):
# the lecturer answered Yes - also when the photo was deleted afterwards ("Delete now" -> deleted_on_request)
ACCEPTED_SQL = "(reviewed_at IS NOT NULL AND status != 'rejected')"
POSITIONS = tuple(f"{r}-{s}" for r in ("back", "middle", "front") for s in ("left", "centre", "right"))
FIRST_HASH = "0" * 64              # the "row before" the first audit row

# Columns shown in lists: everything EXCEPT the photo (the photo is read only by get_photo)
LIST_COLUMNS = ("id, lesson_id, class_id, teacher_id, anon_id, emotion, confidence, severity, captured_at, "
                "image_enc IS NOT NULL AS has_photo, status, reviewed_by, reviewed_at, delete_after, image_deleted_at, "
                "feedback_given, alert_number, position")


def utc_text(moment=None):
    """A time as UTC text, e.g. '2026-11-05T09:14:03Z'."""
    moment = moment or datetime.now(timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@contextmanager
def connect():
    """Like db.connect(), with the two safety switches ON for every capture connection:
    foreign keys (e.g. a capture must belong to a real lesson) and secure_delete (deleted
    photo bytes are overwritten with zeros, not only marked as free)."""
    with db.connect() as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA secure_delete = ON")
        yield connection


def init_tables(connection):
    """Creates the 4 tables (nothing happens if they exist: existing data is kept) and fills
    emotion_priority once from config.py. Called by db.init_db()."""
    for sql in TABLES:                                       # the tables first ...
        connection.execute(sql)
    for table, column, kind in NEW_COLUMNS:                  # ... their new columns (older databases) ...
        if column not in {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}:
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
    allow_switch_actions(connection)                         # ... older audit log: allow switch_on / switch_off ...
    for sql in RULES:                                        # ... then the indexes and triggers
        connection.execute(sql)
    now = utc_text()
    for emotion, level in capture_rules.priority().items():
        connection.execute("INSERT OR IGNORE INTO emotion_priority (emotion, level, updated_by, updated_at) "
                           "VALUES (?, ?, NULL, ?)", (emotion, level, now))


def allow_switch_actions(connection):
    """An audit log made before the privacy update only allows 6 actions (a CHECK rule, which SQLite cannot
    change). Rebuild it ONCE with the new rule: every row is copied unchanged (same id, time, hashes), so the
    hash chain stays valid. The locks (triggers) are created again by init_tables right after this."""
    sql = connection.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'capture_audit_log'").fetchone()
    if sql is None or all(f"'{action}'" in sql[0] for action in ACTIONS):
        return                                               # already allows every action
    connection.execute("DROP TRIGGER IF EXISTS audit_no_update")
    connection.execute("DROP TRIGGER IF EXISTS audit_no_delete")
    connection.execute("ALTER TABLE capture_audit_log RENAME TO capture_audit_log_before_update")
    connection.execute(next(t for t in TABLES if "capture_audit_log (" in t))
    connection.execute("INSERT INTO capture_audit_log (id, capture_id, user_id, action, at, ip, prev_hash, row_hash, class_id) "
                       "SELECT id, capture_id, user_id, action, at, ip, prev_hash, row_hash, class_id "
                       "FROM capture_audit_log_before_update ORDER BY id")
    connection.execute("DROP TABLE capture_audit_log_before_update")


# ---------------- emotion priority ----------------

def get_priority():
    """{emotion: 'critical' / 'normal'} - saved values, happy / surprise / neutral always normal."""
    with connect() as connection:
        saved = {row["emotion"]: row["level"] for row in connection.execute("SELECT emotion, level FROM emotion_priority")}
    return capture_rules.priority(saved)


def set_priority(levels, user_id):
    """Saves the head of department's choice. Returns the emotions that were changed."""
    current, wanted = get_priority(), capture_rules.priority(levels)
    changed = [e for e, level in wanted.items() if current.get(e) != level]
    with connect() as connection:
        for emotion in changed:
            connection.execute("UPDATE emotion_priority SET level = ?, updated_by = ?, updated_at = ? WHERE emotion = ?",
                               (wanted[emotion], user_id, utc_text(), emotion))
    return changed


# ---------------- lesson consent (the existing "Students were informed" tick) ----------------

def record_consent(lesson_id, teacher_id, students_informed, capture_chosen=False, class_id=None, class_allowed=False):
    """Saved when a lesson starts (only while the feature is switched on):
      class_id, class_allowed  the lesson's class and the head of department's consent for it ("Capture allowed")
      capture_chosen           the lecturer used "Capture critical emotions in this lesson" (only if allowed)
      students_informed        the normal-monitoring tick (kept for the record; capture does not depend on it)"""
    with connect() as connection:
        connection.execute("INSERT OR REPLACE INTO lesson_consent (lesson_id, teacher_id, students_informed, "
                           "confirmed_at, capture_chosen, class_id, class_allowed) VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (lesson_id, teacher_id, int(bool(students_informed)), utc_text(),
                            int(bool(class_allowed and capture_chosen)), class_id, int(bool(class_allowed))))


def lessons_using_capture():
    """The lesson ids where the lecturer chose to capture (shown in the reports' lesson list)."""
    with connect() as connection:
        return {row["lesson_id"] for row in connection.execute("SELECT lesson_id FROM lesson_consent WHERE capture_chosen = 1")}


def students_informed(lesson_id):
    """True only if the tick was given for THIS lesson."""
    with connect() as connection:
        row = connection.execute("SELECT students_informed FROM lesson_consent WHERE lesson_id = ?", (lesson_id,)).fetchone()
    return bool(row and row["students_informed"])


def capture_allowed(lesson_id):
    """A photo may be saved only if the head of department allowed capture for the lesson's class (at the
    start AND still now - a class switched off mid-lesson never captures again) AND the lecturer chose it."""
    with connect() as connection:
        row = connection.execute("SELECT capture_chosen, class_id, class_allowed FROM lesson_consent WHERE lesson_id = ?",
                                 (lesson_id,)).fetchone()
    return bool(row and row["capture_chosen"] and row["class_allowed"] and db.class_capture_allowed(row["class_id"]))


# ---------------- captures ----------------

def add_capture(lesson_id, class_id, teacher_id, anon_id, emotion, confidence, severity, photo_jpeg,
                retention_days, captured_at=None, alert_number=None, probabilities=None, position=None):
    """Saves one capture as 'pending'. The JPEG face crop is ENCRYPTED here, before it touches the
    database. Refuses normal emotions, whatever the caller says. Returns the new id.
    probabilities: the 7 calibrated probabilities of that read (numbers only, Part 2).
    position: where the face was in the camera view ("front-left" ...), fixed words only."""
    if not capture_rules.is_critical(emotion, get_priority()):
        raise ValueError(f"{emotion} is not a critical emotion - it is never captured")
    position = position if position in POSITIONS else None
    captured_at = captured_at or datetime.now(timezone.utc)
    delete_after = captured_at + timedelta(days=min(retention_days, capture_rules.LIMITS["retention_days"][1]))
    image_enc = capture_crypto.encrypt(photo_jpeg)
    numbers = json.dumps([round(float(p), 4) for p in probabilities]) if probabilities is not None else None
    with connect() as connection:
        cursor = connection.execute(
            "INSERT INTO critical_captures (lesson_id, class_id, teacher_id, anon_id, emotion, confidence, severity, "
            "captured_at, image_enc, status, delete_after, alert_number, probabilities, position) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?)",
            (lesson_id, class_id, teacher_id, anon_id, emotion, round(float(confidence), 3), severity,
             utc_text(captured_at), image_enc, utc_text(delete_after), alert_number, numbers, position))
        return cursor.lastrowid


# ---------------- Part 2: learning from the teachers' answers (numbers only) ----------------

def save_review_numbers(capture_id, answer):
    """One row per Yes / No: date, class, predicted emotion, the 7 probabilities, the answer. No photo, no ID."""
    with connect() as connection:
        row = connection.execute("SELECT class_id, emotion, probabilities FROM critical_captures WHERE id = ?",
                                 (capture_id,)).fetchone()
        if row is None:
            return
        connection.execute("INSERT INTO capture_review_numbers (reviewed_on, class_id, emotion, probabilities, answer) "
                           "VALUES (?, ?, ?, ?, ?)", (utc_text()[:10], row["class_id"], row["emotion"],
                                                      row["probabilities"], answer))


def raise_after_no(emotion, user_id=None, capture_id=None, ip=None):
    """A "No" raises ONLY this emotion's threshold by CAPTURE_NO_STEP (kept between the min / max limits).
    Saved as a learned limit (capture_calibration) and logged. Returns the new threshold."""
    if not config.CAPTURE_LEARN_FROM_NO or emotion not in CRITICAL_CAPABLE:
        return None
    base = db.get_capture_settings()["min_confidence"]
    current = learned_limits().get(emotion)
    old = current["new_limit"] if current else base
    new = round(min(config.CAPTURE_THRESHOLD_MAX, max(config.CAPTURE_THRESHOLD_MIN, old + config.CAPTURE_NO_STEP)), 2)
    if abs(new - old) < 1e-9:
        return old                                   # already at the maximum
    with connect() as connection:
        reviews = connection.execute("SELECT COUNT(*) FROM capture_review_numbers WHERE emotion = ?",
                                     (emotion,)).fetchone()[0]
        connection.execute("INSERT INTO capture_calibration (emotion, kind, old_limit, new_limit, reviews, precision, "
                           "reached, changed_by, changed_at) VALUES (?, 'learned', ?, ?, ?, NULL, NULL, ?, ?)",
                           (emotion, old, new, reviews, user_id, utc_text()))
    add_audit(capture_id, user_id, "calibrate", ip)
    return new


def thresholds_now():
    """{emotion: threshold used now} for the 4 critical emotions."""
    base = db.get_capture_settings()["min_confidence"]
    learned = learned_limits()
    return {e: learned[e]["new_limit"] if e in learned else base for e in CRITICAL_CAPABLE}


def yes_rates(teacher_id=None):
    """Per critical emotion: Yes, No and the Yes-rate % of the teachers' answers (Review page)."""
    rows = {e: {"emotion": e, "yes": 0, "no": 0, "rate": None} for e in CRITICAL_CAPABLE}
    sql = "SELECT n.emotion, n.answer, COUNT(*) AS n FROM capture_review_numbers n"
    params = []
    if teacher_id is not None:
        # v1.4.3: the classes this teacher is assigned to (a class can have several teachers)
        sql += " JOIN class_teachers ct ON ct.class_id = n.class_id WHERE ct.teacher_id = ?"
        params.append(teacher_id)
    with connect() as connection:
        for r in connection.execute(sql + " GROUP BY n.emotion, n.answer", params):
            if r["emotion"] in rows:
                rows[r["emotion"]][r["answer"]] = r["n"]
    for row in rows.values():
        answered = row["yes"] + row["no"]
        row["rate"] = round(100 * row["yes"] / answered) if answered else None
    return list(rows.values())


def get_capture(capture_id):
    """One capture WITHOUT the photo (or None)."""
    with connect() as connection:
        return connection.execute(f"SELECT {LIST_COLUMNS} FROM critical_captures WHERE id = ?", (capture_id,)).fetchone()


def list_captures(lesson_id=None, status=None, emotion=None, teacher_id=None):
    """Captures WITHOUT the photos, most severe first. teacher_id = only that lecturer's captures."""
    where, values = [], []
    for column, value in (("lesson_id", lesson_id), ("status", status), ("emotion", emotion), ("teacher_id", teacher_id)):
        if value is not None:
            where.append(f"{column} = ?")          # the column names are fixed here, only the values come from outside
            values.append(value)
    sql = (f"SELECT {LIST_COLUMNS} FROM critical_captures" + (" WHERE " + " AND ".join(where) if where else "")
           + " ORDER BY severity DESC, confidence DESC, captured_at")
    with connect() as connection:
        return connection.execute(sql, values).fetchall()


def get_photo(capture_id):
    """The JPEG face crop, decrypted IN MEMORY only (None after deletion or if the key was lost).
    Only for showing it to the lecturer / head of department - never for exports."""
    with connect() as connection:
        row = connection.execute("SELECT image_enc FROM critical_captures WHERE id = ?", (capture_id,)).fetchone()
    if row is None or row["image_enc"] is None:
        return None
    return capture_crypto.decrypt(row["image_enc"])


def delete_image(capture_id, status):
    """Deletes ONLY the photo (image_enc = NULL) and sets the new status. The numbers stay.
    secure_delete overwrites the freed bytes; vacuum() after the clean-up rebuilds the file."""
    if status not in ("rejected", "expired", "deleted_on_request", "accepted"):
        raise ValueError(f"Unknown status after deletion: {status}")
    with connect() as connection:
        connection.execute("UPDATE critical_captures SET image_enc = NULL, image_deleted_at = ?, status = ? "
                           "WHERE id = ? AND image_deleted_at IS NULL", (utc_text(), status, capture_id))
    db.truncate_wal()             # WAL (Phase 1): no older page with the photo stays in the -wal file


def set_review(capture_id, status, user_id):
    """The lecturer's answer: 'accepted' (Yes, correct) or 'rejected' (No, wrong).
    Only a PENDING capture can be reviewed. Returns True if it was changed."""
    if status not in ("accepted", "rejected"):
        raise ValueError(f"Unknown review answer: {status}")
    with connect() as connection:
        cursor = connection.execute("UPDATE critical_captures SET status = ?, reviewed_by = ?, reviewed_at = ? "
                                    "WHERE id = ? AND status = 'pending'", (status, user_id, utc_text(), capture_id))
        return cursor.rowcount == 1


def set_feedback_given(capture_id, given):
    """Accepted cases page: the head of department gave the student support / feedback (yes or no)."""
    with connect() as connection:
        connection.execute("UPDATE critical_captures SET feedback_given = ? WHERE id = ? AND status = 'accepted'",
                           (int(bool(given)), capture_id))


def lessons_with_captures(teacher_id=None):
    """The lessons that have captures (for the Review page filter), newest first, with the class name."""
    sql = ("SELECT c.lesson_id, s.started_at, cl.course_code, cl.course_name, COUNT(*) AS captures "
           "FROM critical_captures c JOIN sessions s ON s.id = c.lesson_id "
           "LEFT JOIN classes cl ON cl.id = c.class_id"
           + (" WHERE c.teacher_id = ?" if teacher_id is not None else "")
           + " GROUP BY c.lesson_id ORDER BY s.started_at DESC")
    with connect() as connection:
        return connection.execute(sql, (teacher_id,) if teacher_id is not None else ()).fetchall()


def list_accepted(days=7):
    """Accepted cases page (head of department): accepted captures of the last `days` days,
    with the teacher's and the class name - never a student name (the system has none)."""
    since = utc_text(datetime.now(timezone.utc) - timedelta(days=days))
    with connect() as connection:
        return connection.execute(
            "SELECT c.id, c.lesson_id, c.class_id, c.teacher_id, c.anon_id, c.emotion, c.confidence, c.captured_at, "
            "c.delete_after, c.feedback_given, c.image_enc IS NOT NULL AS has_photo, "
            "u.name AS teacher_name, cl.course_code, cl.course_name "
            "FROM critical_captures c LEFT JOIN users u ON u.id = c.teacher_id LEFT JOIN classes cl ON cl.id = c.class_id "
            "WHERE c.status = 'accepted' AND c.captured_at >= ? ORDER BY cl.course_code, c.captured_at DESC",
            (since,)).fetchall()


CRITICAL_CAPABLE = ("sad", "angry", "fear", "disgust")


def review_stats(teacher_id=None, lesson_ids=None):
    """Numbers for the reports (overall and per emotion):
      captured      all captures
      reviewed      the lecturer answered Yes or No (reviewed_at is set)
      accepted      answered Yes (also if the photo was later removed with "Delete now")
      rejected      answered No
      not_reviewed  never answered (pending or expired) - never counted as a case
      precision     lecturer-confirmed precision = accepted / reviewed x 100 (None if nothing reviewed)
      false_rate    false capture rate (Step H, item 12) = rejected (lecturer said No) / reviewed x 100"""
    where, values = [], []
    if teacher_id is not None:
        where.append("teacher_id = ?")
        values.append(teacher_id)
    if lesson_ids is not None:                         # only these lessons (e.g. one lesson, or one week)
        lesson_ids = list(lesson_ids) or [-1]
        where.append(f"lesson_id IN ({', '.join('?' for _ in lesson_ids)})")     # one ? per lesson
        values.extend(lesson_ids)
    sql = "SELECT emotion, status, reviewed_at IS NOT NULL AS reviewed FROM critical_captures"
    with connect() as connection:
        rows = connection.execute(sql + (" WHERE " + " AND ".join(where) if where else ""), values).fetchall()

    def numbers(selected):
        reviewed = [r for r in selected if r["reviewed"]]
        rejected = sum(1 for r in reviewed if r["status"] == "rejected")
        accepted = len(reviewed) - rejected
        return {"captured": len(selected), "reviewed": len(reviewed), "accepted": accepted, "rejected": rejected,
                "not_reviewed": len(selected) - len(reviewed),
                "precision": round(100 * accepted / len(reviewed)) if reviewed else None,
                "false_rate": round(100 * rejected / len(reviewed)) if reviewed else None}

    return {"overall": numbers(rows),
            "per_emotion": {e: numbers([r for r in rows if r["emotion"] == e]) for e in CRITICAL_CAPABLE}}


# ---------------- learns from the lecturer (upgrade Step C) ----------------

def _last_reset(connection, emotion):
    row = connection.execute("SELECT changed_at FROM capture_calibration WHERE emotion = ? AND kind = 'reset' "
                             "ORDER BY id DESC LIMIT 1", (emotion,)).fetchone()
    return row["changed_at"] if row else ""


def answers_since_reset(emotion):
    """The lecturer's answers for one emotion since the last reset: [(confidence 0-1, accepted True/False)].
    Yes = accepted (also if the photo was later deleted), No = rejected. Numbers only, never a photo."""
    with connect() as connection:
        since = _last_reset(connection, emotion)
        rows = connection.execute("SELECT confidence, status FROM critical_captures WHERE emotion = ? "
                                  "AND reviewed_at IS NOT NULL AND reviewed_at > ? ORDER BY id", (emotion, since)).fetchall()
    return [(row["confidence"], row["status"] != "rejected") for row in rows]


def learned_limits():
    """{emotion: newest learned row} for the emotions that have a learned limit now (none after a reset)."""
    limits = {}
    with connect() as connection:
        for emotion in CRITICAL_CAPABLE:
            row = connection.execute("SELECT * FROM capture_calibration WHERE emotion = ? ORDER BY id DESC LIMIT 1",
                                     (emotion,)).fetchone()
            if row and row["kind"] == "learned":
                limits[emotion] = dict(row)
    return limits


def recalibrate(emotion, user_id=None, capture_id=None, ip=None):
    """Called after every Yes / No: works out the emotion's limit again from all its answers since the last
    reset (core/calibration.py). A NEW limit is saved and logged; the same limit changes nothing.
    Returns the learned row now (or None). Does nothing while config.FEEDBACK_CALIBRATION is off."""
    if not config.FEEDBACK_CALIBRATION or emotion not in CRITICAL_CAPABLE:
        return None
    from core import calibration
    base = db.get_capture_settings()["min_confidence"]
    result = calibration.choose_limit(answers_since_reset(emotion), base)
    current = learned_limits().get(emotion)
    if result is None or (current and abs(current["new_limit"] - result["limit"]) < 1e-9):
        return current
    with connect() as connection:
        connection.execute("INSERT INTO capture_calibration (emotion, kind, old_limit, new_limit, reviews, precision, "
                           "reached, changed_by, changed_at) VALUES (?, 'learned', ?, ?, ?, ?, ?, ?, ?)",
                           (emotion, current["new_limit"] if current else base, result["limit"], result["reviews"],
                            result["precision"], int(result["reached"]), user_id, utc_text()))
    add_audit(capture_id, user_id, "calibrate", ip)
    return learned_limits().get(emotion)


def reset_calibration(user_id, ip=None):
    """The head of department's Reset: every emotion goes back to the normal setting and the learning starts
    again from new answers. Logged. Returns the emotions that had a learned limit."""
    learned = learned_limits()
    with connect() as connection:
        for emotion in CRITICAL_CAPABLE:
            row = learned.get(emotion)
            connection.execute("INSERT INTO capture_calibration (emotion, kind, old_limit, new_limit, reviews, precision, "
                               "reached, changed_by, changed_at) VALUES (?, 'reset', ?, NULL, 0, NULL, NULL, ?, ?)",
                               (emotion, row["new_limit"] if row else None, user_id, utc_text()))
    add_audit(None, user_id, "calibration_reset", ip)
    return sorted(learned)


def calibration_overview():
    """For the Settings card: per critical emotion the limit used now, the answers since the last reset and
    the share of Yes at that limit. Numbers only."""
    from core import calibration
    base = db.get_capture_settings()["min_confidence"]
    learned = learned_limits()
    rows = []
    for emotion in CRITICAL_CAPABLE:
        answers = answers_since_reset(emotion)
        limit = learned[emotion]["new_limit"] if emotion in learned else base
        precision, _ = calibration.precision_at(answers, limit)
        rows.append({"emotion": emotion, "limit": limit, "learned": emotion in learned, "answers": len(answers),
                     "precision": None if precision is None else round(100 * precision),
                     "needed": max(0, config.CALIBRATION_MIN_REVIEWS - len(answers))})
    return rows


def alert_reviews(lesson_id):
    """What the lecturer's answers mean for the class alerts of one lesson:
    {alert number: "confirmed" (at least one linked capture answered Yes) or
                   "rejected"  (every answered linked capture was No = "rejected by lecturer")}.
    Alerts without answered captures are not in the answer (they count as before).
    Worked out from the captures each time, so the alerts table itself is never changed."""
    with connect() as connection:
        rows = connection.execute("SELECT alert_number, status FROM critical_captures WHERE lesson_id = ? "
                                  "AND alert_number IS NOT NULL AND reviewed_at IS NOT NULL", (lesson_id,)).fetchall()
    answers = {}
    for row in rows:
        verdict = "rejected" if row["status"] == "rejected" else "confirmed"
        if answers.get(row["alert_number"]) != "confirmed":          # one Yes is enough to confirm the alert
            answers[row["alert_number"]] = verdict
    return answers


# ---------------- automatic clean-up (Step 5) ----------------

def cleanup(now=None):
    """Deletes every photo whose delete_after has passed (at every start + once a day):
      accepted -> photo deleted, status stays "accepted" (still counted), audit "auto_delete"
      pending  -> photo deleted, status "expired" (never counted),          audit "expire"
    The rows with the numbers stay. Every run is written to capture_cleanup_log (proof, no image),
    and the file is rebuilt (VACUUM) when something was deleted. Returns the numbers of this run.
    Phase 1: first empties any -wal file that a page reader blocked after an earlier deletion."""
    db.retry_wal_cleanup()
    now_text = utc_text(now)
    with connect() as connection:
        due = connection.execute("SELECT id, status FROM critical_captures WHERE image_enc IS NOT NULL "
                                 "AND delete_after <= ?", (now_text,)).fetchall()
    expired = auto_deleted = 0
    for row in due:
        if row["status"] == "pending":
            delete_image(row["id"], "expired")
            add_audit(row["id"], None, "expire")
            expired += 1
        else:                                         # accepted (others have no photo any more)
            delete_image(row["id"], row["status"])
            add_audit(row["id"], None, "auto_delete")
            auto_deleted += 1
    vacuumed = bool(due)
    if vacuumed:
        vacuum()
    with connect() as connection:
        connection.execute("INSERT INTO capture_cleanup_log (ran_at, expired, auto_deleted, vacuumed) VALUES (?, ?, ?, ?)",
                           (now_text, expired, auto_deleted, int(vacuumed)))
    return {"expired": expired, "auto_deleted": auto_deleted, "vacuumed": vacuumed}


def last_cleanup():
    """The newest clean-up run (or None)."""
    with connect() as connection:
        return connection.execute("SELECT * FROM capture_cleanup_log ORDER BY id DESC LIMIT 1").fetchone()


def count_by_status(lesson_id=None, teacher_id=None):
    """{'pending': 3, 'accepted': 1, ...} - every status is in the answer (0 if none)."""
    counts = dict.fromkeys(STATUSES, 0)
    # an accepted case whose photo was deleted on request still counts as accepted (ACCEPTED_SQL)
    sql = (f"SELECT CASE WHEN {ACCEPTED_SQL} THEN 'accepted' ELSE status END AS shown, COUNT(*) AS n "
           "FROM critical_captures WHERE 1 = 1")
    values = []
    if lesson_id is not None:
        sql += " AND lesson_id = ?"
        values.append(lesson_id)
    if teacher_id is not None:
        sql += " AND teacher_id = ?"
        values.append(teacher_id)
    with connect() as connection:
        for row in connection.execute(sql + " GROUP BY shown", values):
            counts[row["shown"]] = row["n"]
    return counts


# ---------------- audit log: append-only + hash chain ----------------

def _row_hash(prev_hash, capture_id, user_id, action, at, ip, class_id=None):
    """SHA-256 of this row's values + the hash of the row before it. Changing ANY earlier row
    changes its hash, so every row after it no longer fits (the chain is broken).
    class_id (class_on / class_off rows) is part of the hash only when it is set, so older rows keep their hash."""
    values = (prev_hash, capture_id, user_id, action, at, ip) + ((class_id,) if class_id is not None else ())
    text = "|".join(str(value) for value in values)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def add_audit(capture_id, user_id, action, ip=None, class_id=None):
    if action not in ACTIONS:
        raise ValueError(f"Unknown audit action: {action}")
    with connect() as connection:
        connection.execute("BEGIN IMMEDIATE")          # nobody else can add a row between reading and writing
        last = connection.execute("SELECT row_hash FROM capture_audit_log ORDER BY id DESC LIMIT 1").fetchone()
        prev_hash = last["row_hash"] if last else FIRST_HASH
        at = utc_text()
        connection.execute("INSERT INTO capture_audit_log (capture_id, user_id, action, at, ip, prev_hash, row_hash, class_id) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                           (capture_id, user_id, action, at, ip, prev_hash,
                            _row_hash(prev_hash, capture_id, user_id, action, at, ip, class_id), class_id))


def audit_log(capture_id=None):
    sql = "SELECT * FROM capture_audit_log" + (" WHERE capture_id = ?" if capture_id is not None else "") + " ORDER BY id"
    with connect() as connection:
        return connection.execute(sql, (capture_id,) if capture_id is not None else ()).fetchall()


def verify_audit_log():
    """The "Check audit log" button: recalculates the whole chain.
    Returns {"ok": True/False, "checked": rows that are fine, "bad_id": first changed row or None}."""
    prev_hash, checked = FIRST_HASH, 0
    for row in audit_log():
        expected = _row_hash(prev_hash, row["capture_id"], row["user_id"], row["action"], row["at"], row["ip"],
                             row["class_id"])
        if row["prev_hash"] != prev_hash or row["row_hash"] != expected:
            return {"ok": False, "checked": checked, "bad_id": row["id"]}
        prev_hash, checked = row["row_hash"], checked + 1
    return {"ok": True, "checked": checked, "bad_id": None}


# ---------------- clean file + copies without photos ----------------

def vacuum(database_path=None):
    """Rebuilds the database file, so not even freed pages keep old photo bytes.
    Runs after the daily clean-up (VACUUM cannot run inside a transaction, so its own connection)."""
    db.check_database_allowed(database_path or config.DATABASE_PATH)     # never the real file during tests
    connection = sqlite3.connect(database_path or config.DATABASE_PATH, isolation_level=None,
                                 timeout=config.DATABASE_BUSY_TIMEOUT_SECONDS)
    try:
        connection.execute("PRAGMA secure_delete = ON")
        connection.execute("VACUUM")
    finally:
        connection.close()
    db.truncate_wal(database_path or config.DATABASE_PATH)   # WAL: the rebuilt pages go into the file, -wal emptied


def strip_photos(database_path):
    """For a COPY of the database (backup, test copy): removes every photo and rebuilds the file.
    Never use it on the real database - there the photos are removed one by one with their status."""
    if os.path.abspath(database_path) == os.path.abspath(config.REAL_DATABASE_PATH):
        raise ValueError("strip_photos is only for copies of the database")
    db.check_database_allowed(database_path)                             # never the real file during tests
    connection = sqlite3.connect(database_path, isolation_level=None)
    try:
        connection.execute("PRAGMA secure_delete = ON")
        has_table = connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'critical_captures'").fetchone()
        if has_table:
            connection.execute("UPDATE critical_captures SET image_enc = NULL WHERE image_enc IS NOT NULL")
        connection.execute("VACUUM")
        # a copy made from a WAL database is a WAL database too: empty its -wal file now (no photo page left there)
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        connection.close()
