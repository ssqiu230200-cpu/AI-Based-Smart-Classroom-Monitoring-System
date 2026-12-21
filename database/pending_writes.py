# ============================================================
# SMART CLASSROOM - writes that could not be saved yet (Phase 1 background writer, Dec 2026)
#
# When the database stays locked / unavailable after the writer's retries, or the writer's queue is full, the
# write is NOT dropped: it is appended to "<database>.pending_writes.jsonl" next to the database - a plain text
# file, independent of SQLite, so it works even while the database does not.
#   - numbers and short fixed words only (the same values the database would get) - never an image or a name
#   - at the next start (db.init_db) every line is written into the database again (replay); a per-second record
#     is saved at most once (unique key lesson + interval), so a replay can never make a duplicate
#   - lines that still fail stay in the file; the counts are reported (never silently lost)
# ============================================================

import json
import os
import threading

import config

_lock = threading.Lock()
SUFFIX = ".pending_writes.jsonl"


def path_for(database_path=None):
    return os.path.abspath(database_path or config.DATABASE_PATH) + SUFFIX


def append(items, error, database_path=None):
    """items: [(function name, args)] of database/db.py. Returns how many were kept in the file."""
    if not items:
        return 0
    lines = [json.dumps({"call": name, "args": list(args), "error": str(error)[:200]}, default=float)
             for name, args in items]
    with _lock:
        with open(path_for(database_path), "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
            f.flush()
            os.fsync(f.fileno())
    return len(lines)


def read(database_path=None):
    path = path_for(database_path)
    if not os.path.exists(path):
        return []
    out = []
    with _lock, open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    out.append({"call": None, "args": [], "error": "unreadable line"})
    return out


def failed_intervals(session_id, database_path=None):
    """Interval numbers of this lesson's per-second records that are waiting in the file."""
    return {item["args"][1].get("interval") for item in read(database_path)
            if item.get("call") == "add_record" and item["args"] and item["args"][0] == session_id
            and isinstance(item["args"][1], dict) and item["args"][1].get("interval") is not None}


def replay(database_path=None):
    """Writes every waiting line into the database (one transaction per line). Lines that work are removed from
    the file, the others stay. Returns {"replayed": n, "still_waiting": n}."""
    from database import db
    items = read(database_path)
    if not items:
        return {"replayed": 0, "still_waiting": 0}
    left = []
    for item in items:
        function = getattr(db, item.get("call") or "", None)
        if function is None or item.get("call") not in ALLOWED_CALLS:
            left.append(item)
            continue
        try:
            function(*item["args"])
        except Exception as problem:                 # still not possible: keep it, with the newest reason
            left.append({**item, "error": str(problem)[:200]})
    with _lock:
        path = path_for(database_path)
        if left:
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(json.dumps(i, default=float) for i in left) + "\n")
        elif os.path.exists(path):
            os.remove(path)
    return {"replayed": len(items) - len(left), "still_waiting": len(left)}


def mark_waiting_as_gaps(database_path=None):
    """Per-second records that are STILL waiting after the replay: their intervals are saved as gaps with the
    reason 'write_failed' (if the record arrives later, it counts as recorded and the gap is ignored).
    Returns how many intervals were marked."""
    from database import db
    marked = 0
    for item in read(database_path):
        if item.get("call") != "add_record" or len(item.get("args", [])) < 2 or not isinstance(item["args"][1], dict):
            continue
        session_id, interval = item["args"][0], item["args"][1].get("interval")
        if interval is None:
            continue
        try:
            db.add_gap(session_id, {"first": interval, "last": interval, "reason": "write_failed"})
            marked += 1
        except Exception:                            # e.g. the lesson itself is not in the database: stays in the file
            continue
    return marked


# Only these database/db.py functions may be called from the file (numbers + fixed words, never a photo)
ALLOWED_CALLS = {"add_record", "add_gap", "add_minute", "save_alert", "save_insight", "save_suggestions",
                 "add_tip_feedback", "add_tip_result", "save_coach_message", "save_coach_check", "save_instant_alert",
                 "save_coach_tip_feedback", "save_coach_tip_after"}
