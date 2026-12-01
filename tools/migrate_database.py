# ============================================================
# SMART CLASSROOM - database migration with checks, backup and rollback (Phase 1, Dec 2026)
# Stop the dashboard first. Run from the project folder (venv active):
#
#   python tools\migrate_database.py --check           read only: version, settings, duplicates, foreign keys
#   python tools\migrate_database.py --apply           safety copy (no photos) -> migrate -> verify every table
#   python tools\migrate_database.py --rollback        undo version 1 IN PLACE (keeps every row written since)
#   add  --db PATH  to work on a copy instead of smart_classroom.db
#
# --apply never deletes or changes a row: if the data does not fit a new rule it stops and changes nothing.
# --rollback removes only what version 1 added (indexes, schema_migrations, WAL) - no file is restored,
# so a photo deleted after the migration can never come back.
# Results (numbers only) are saved in results\phase1_db_safety\.
# ============================================================

import argparse
import hashlib
import json
import os
import sqlite3
import sys
from datetime import datetime

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT)

import config                                         # noqa: E402
from web import migrations                            # noqa: E402
from web.capture_store import strip_photos            # noqa: E402

BACKUPS = os.path.join(os.path.dirname(PROJECT), "SmartClassroomProject_backups")
RESULTS = os.path.join(PROJECT, "results", "phase1_db_safety")
ADDED_TABLES = {"schema_migrations"}


def open_db(path):
    connection = sqlite3.connect(path, timeout=config.DATABASE_BUSY_TIMEOUT_SECONDS)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def table_fingerprints(path):
    """Every table: number of rows + SHA-256 of all its rows (to prove nothing changed)."""
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        out = {}
        for (table,) in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"):
            rows = connection.execute(f"SELECT * FROM [{table}] ORDER BY rowid").fetchall()
            out[table] = {"rows": len(rows), "sha256": hashlib.sha256(repr(rows).encode()).hexdigest()}
        return out
    finally:
        connection.close()


def status(path):
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return {"journal_mode": connection.execute("PRAGMA journal_mode").fetchone()[0],
                "user_version": migrations.version(connection),
                "integrity": connection.execute("PRAGMA integrity_check").fetchone()[0],
                "indexes": sorted(r[0] for r in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL")),
                **migrations.conflicts(connection)}
    finally:
        connection.close()


def dashboard_running():
    """True if a python process runs app.py (the migration must not run under a live lesson)."""
    try:
        import psutil
    except ImportError:
        return False
    for process in psutil.process_iter(["name", "cmdline"]):
        try:
            if "python" in (process.info["name"] or "").lower() and any(
                    part.lower().endswith("app.py") for part in (process.info["cmdline"] or [])):
                return True
        except (psutil.Error, TypeError):
            continue
    return False


def safety_copy(path):
    """Copy made with SQLite's backup (consistent), photos removed (project privacy rule), checksum saved."""
    folder = os.path.join(BACKUPS, f"before_migration_v{migrations.SCHEMA_VERSION}_{datetime.now():%Y%m%d_%H%M%S}")
    os.makedirs(folder)
    target = os.path.join(folder, os.path.basename(path))
    source, copy = sqlite3.connect(path), sqlite3.connect(target)
    try:
        source.backup(copy)
    finally:
        copy.close()
        source.close()
    strip_photos(target)
    with open(target, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    checker = sqlite3.connect(target)
    try:
        check = checker.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        checker.close()
    with open(os.path.join(folder, "SHA256SUMS.txt"), "w") as f:
        f.write(f"{digest}  {os.path.basename(target)}\n")
    return {"folder": folder, "sha256": digest, "integrity": check}


def compare(before, after):
    """Tables that existed before must be identical; new tables are listed separately."""
    changed = [t for t in before if before[t] != after.get(t)]
    added = sorted(set(after) - set(before))
    return {"tables_checked": len(before), "tables_changed": changed, "tables_added": added}


def apply(path):
    report = {"action": "apply", "database": os.path.basename(path), "time": datetime.now().isoformat(timespec="seconds"),
              "status_before": status(path)}
    before = report["status_before"]
    if before["integrity"] != "ok" or before["foreign_key_violations"] or any(before["duplicates"].values()):
        report["result"] = "STOPPED: conflicts found, nothing changed"
        return report
    if before["user_version"] >= migrations.SCHEMA_VERSION and before["journal_mode"] == "wal":
        report["result"] = f"already at version {before['user_version']}: nothing to do"
        report["status_after"] = before
        return report
    tables_before = table_fingerprints(path)
    report["safety_copy"] = safety_copy(path)
    report["journal_mode_set"] = migrations.enable_wal(path, config.DATABASE_BUSY_TIMEOUT_SECONDS)
    connection = open_db(path)
    try:
        with connection:                                  # one transaction: all or nothing
            migrations.apply(connection)
    finally:
        connection.close()
    report["status_after"] = status(path)
    report["tables"] = compare(tables_before, table_fingerprints(path))
    ok = (not report["tables"]["tables_changed"] and report["status_after"]["integrity"] == "ok"
          and report["status_after"]["user_version"] == migrations.SCHEMA_VERSION
          and report["status_after"]["journal_mode"] == "wal" and not report["status_after"]["foreign_key_violations"])
    report["result"] = "OK" if ok else "CHECK FAILED - see tables / status_after"
    return report


def rollback(path):
    """Undo version 1 in place: drop what it added, journal back to DELETE, user_version 0. Rows are kept."""
    report = {"action": "rollback", "database": os.path.basename(path), "time": datetime.now().isoformat(timespec="seconds"),
              "status_before": status(path)}
    tables_before = table_fingerprints(path)
    connection = open_db(path)
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")          # all drops together or none
            for name, _, _ in migrations.UNIQUE_INDEXES + migrations.INDEXES:
                connection.execute(f"DROP INDEX IF EXISTS {name}")
            connection.execute("DROP TABLE IF EXISTS schema_migrations")
            connection.execute("PRAGMA user_version = 0")
    finally:
        connection.close()
    connection = sqlite3.connect(path, isolation_level=None, timeout=config.DATABASE_BUSY_TIMEOUT_SECONDS)
    try:
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        report["journal_mode_set"] = connection.execute("PRAGMA journal_mode = DELETE").fetchone()[0]
    finally:
        connection.close()
    report["status_after"] = status(path)
    after = table_fingerprints(path)
    kept = {t: v for t, v in tables_before.items() if t not in ADDED_TABLES}
    report["tables"] = {"tables_checked": len(kept), "tables_changed": [t for t in kept if kept[t] != after.get(t)],
                        "tables_removed": sorted(set(tables_before) - set(after))}
    ok = (not report["tables"]["tables_changed"] and report["status_after"]["integrity"] == "ok"
          and report["status_after"]["user_version"] == 0 and report["status_after"]["journal_mode"] == "delete")
    report["result"] = "OK" if ok else "CHECK FAILED"
    return report


def save(report):
    os.makedirs(RESULTS, exist_ok=True)
    name = f"{report['action']}_{report['database'].replace('.', '_')}_{datetime.now():%Y%m%d_%H%M%S}.json"
    with open(os.path.join(RESULTS, name), "w") as f:
        json.dump(report, f, indent=1)
    return name


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Smart Classroom database migration")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    group.add_argument("--rollback", action="store_true")
    parser.add_argument("--db", default=config.REAL_DATABASE_PATH)
    parser.add_argument("--no-report", action="store_true", help="do not save a report file (test copies)")
    args = parser.parse_args()
    path = os.path.abspath(args.db)
    if not os.path.exists(path):
        sys.exit(f"Database not found: {path}")
    if args.check:
        print(json.dumps(status(path), indent=1))
        sys.exit(0)
    if os.path.samefile(path, config.REAL_DATABASE_PATH) and dashboard_running():
        sys.exit("The dashboard (app.py) is running. Stop it first, then run this again.")
    result = apply(path) if args.apply else rollback(path)
    if not args.no_report:
        result["report_file"] = save(result)
    print(json.dumps({k: v for k, v in result.items() if k != "status_before"}, indent=1))
    sys.exit(0 if result["result"].startswith(("OK", "already")) else 2)
