# ============================================================
# SMART CLASSROOM - safe copy of the database (critical emotion capture, Step 2b)
#
# Makes a copy of smart_classroom.db WITHOUT any capture photos (only the numbers stay),
# so a backup can never leak face photos. Use this instead of copying the .db file by hand.
#
#   python tools\database\backup_database.py                 -> ..\SmartClassroomProject_backups\smart_classroom_<date>.db
#   python tools\database\backup_database.py D:\copy.db      -> that file
# ============================================================

import os
import sqlite3
import sys
from datetime import datetime

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT)

import config                                     # noqa: E402
from web.capture_store import strip_photos        # noqa: E402


def backup(target):
    """Copies the real database with SQLite's own backup (safe even while the dashboard runs),
    then removes every photo from the COPY and rebuilds it."""
    source = sqlite3.connect(config.REAL_DATABASE_PATH)
    copy = sqlite3.connect(target)
    try:
        source.backup(copy)
    finally:
        copy.close()
        source.close()
    strip_photos(target)
    return target


if __name__ == "__main__":
    default = os.path.join(os.path.dirname(PROJECT), "SmartClassroomProject_backups",
                           f"smart_classroom_{datetime.now():%Y-%m-%d_%H%M}.db")
    target = sys.argv[1] if len(sys.argv) > 1 else default
    os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    print("Backup without photos saved:", backup(target))
