# ============================================================
# SMART CLASSROOM - one dashboard per database file (Phase 1, session reliability, Dec 2026)
#
# The dashboard holds an operating-system lock on "<database>.lock" for as long as it runs.
#   - A second dashboard on the same database sees the lock and stops ("already running") - it can never
#     close the first one's running lesson.
#   - Recovery of interrupted lessons (web/db.recover_interrupted_sessions) runs ONLY by the process that holds
#     the lock, so a maintenance tool started while a lesson runs cannot end that lesson.
#   - Windows releases the lock automatically when the program ends or crashes (no stale lock after a crash).
# The lock file is empty: no data, no image, no name.
# ============================================================

import os

try:
    import msvcrt                     # Windows
except ImportError:                   # pragma: no cover - Linux / macOS
    msvcrt = None
    import fcntl

_HELD = {}                            # normalised database path -> open lock file (kept open while held)


def _key(database_path):
    return os.path.normcase(os.path.abspath(database_path))


def lock_path(database_path):
    return os.path.abspath(database_path) + ".lock"


def _try_lock(handle):
    try:
        if msvcrt is not None:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:                         # pragma: no cover
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def acquire(database_path):
    """Takes the lock for this database (kept until release() or the end of the program).
    Returns True if this process holds it now, False if another program holds it."""
    key = _key(database_path)
    if key in _HELD:
        return True
    handle = open(lock_path(database_path), "a+b")
    if not _try_lock(handle):
        handle.close()
        return False
    _HELD[key] = handle
    return True


def release(database_path):
    handle = _HELD.pop(_key(database_path), None)
    if handle is None:
        return
    try:
        if msvcrt is not None:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:                         # pragma: no cover
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass
    handle.close()


def held(database_path):
    """True if THIS process holds the lock."""
    return _key(database_path) in _HELD


def other_holder(database_path):
    """True if ANOTHER program holds the lock now (checked by trying it for a moment)."""
    if held(database_path):
        return False
    if acquire(database_path):
        release(database_path)
        return False
    return True
