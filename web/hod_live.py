# ============================================================
# SMART CLASSROOM - Head of Department live view (v1.3.0, presentation day)
#
# The head of department can open the teacher's RUNNING class from another laptop or a phone, VIEW ONLY:
# class engagement, overall class mood, the engagement timeline, alerts and the lesson timer.
#   - All numbers come from the server (from the teacher's camera). The HoD page never opens the HoD device's
#     camera; it has no Start / Stop and no capture controls (refused on the server too, app.py).
#   - v1.3.1 "Live class" (admin menu): also the SAME camera picture the teacher sees (/video_feed: made once by the
#     laptop's camera loop, with the teacher's label setting; viewers never run detection or the model), the face
#     count and the expression mix. No student list, no names; nothing is saved on the viewing device.
#   - v1.4.0 "Watch Live Class": an eligible running lesson (may_share_by_itself) is available here by itself; the
#     teacher is told while the HoD is viewing and can still press "Stop sharing" (closes the view at once).
#     config.AUTO_SHARE_WITH_HEAD = False: only after the teacher presses "Share class with admin", as before.
#   - While a HoD has the class open, the teacher's Live Monitor shows "Head of Department is viewing".
#     A HoD counts as "viewing" while their page asked for the numbers in the last VIEW_SECONDS seconds
#     (the page asks every 2 s), or until the page says it left. Kept in memory only, never saved.
# ============================================================

import threading
import time

import config
from database import db

VIEW_SECONDS = 8                      # a HoD page that stopped asking for this long has left
_lock = threading.Lock()
_viewers = {}                         # session id -> {HoD user id: last time the page asked}


def seen(session_id, user_id, now=None):
    """The HoD page of this user asked for the numbers of this lesson just now."""
    with _lock:
        _viewers.setdefault(session_id, {})[user_id] = now if now is not None else time.time()


def left(session_id, user_id):
    """The HoD closed the page or went back to the list."""
    with _lock:
        _viewers.get(session_id, {}).pop(user_id, None)


def viewing(session_id, now=None):
    """True while at least one head of department has this lesson open."""
    if session_id is None:
        return False
    now = now if now is not None else time.time()
    with _lock:
        people = _viewers.get(session_id, {})
        for user_id, last in list(people.items()):
            if now - last > VIEW_SECONDS:
                del people[user_id]
        return bool(people)


def reset():
    """Forget every viewer (tests, and a new dashboard start)."""
    with _lock:
        _viewers.clear()


def _teacher_name(teacher_id):
    teacher = db.get_user(teacher_id) if teacher_id else None
    return teacher["name"] if teacher is not None else None


def may_share_by_itself(meta, is_demo=False):
    """v1.4.0: is a lesson that starts now available to the head of department without the teacher pressing Share?
    Only a lesson of a real class whose teacher confirmed that the students were informed (or the simulated class)."""
    return bool(config.AUTO_SHARE_WITH_HEAD and meta.get("teacher_id") and meta.get("class_id")
                and (is_demo or meta.get("students_informed")))


def teacher_name(engine):
    """The name of the running lesson's teacher (for the head of department's view)."""
    return _teacher_name((engine.session_meta or {}).get("teacher_id")) if engine is not None else None


def is_shared(engine):
    """True while the running lesson is shared with the head of department (in memory only): by itself at the start
    (may_share_by_itself) or with the teacher's button, until the teacher presses "Stop sharing".
    A lesson the head of department started on the laptop is their own: always visible in their Live class."""
    if engine is None or not engine.running:
        return False
    meta = engine.session_meta or {}
    if meta.get("shared"):
        return True
    starter = db.get_user(meta["started_by"]) if meta.get("started_by") else None
    return bool(starter is not None and db.is_admin(starter))


def running_classes(engine, session_id, now=None):
    """The lessons running now AND shared by their teacher (one camera = at most one lesson on this server)."""
    if engine is None or not engine.running or session_id is None or getattr(engine, "session_start", None) is None \
            or not is_shared(engine):
        return []
    now = now if now is not None else time.time()
    meta = engine.session_meta or {}
    snap = engine.snapshot()
    return [{"session_id": session_id, "class_name": snap["class_name"], "teacher": _teacher_name(meta.get("teacher_id")),
             "started": snap["session_start"], "elapsed_s": max(0, round(now - engine.session_start)),
             "students": snap["stats"].get("total", 0), "demo": snap["demo"]}]


def view_data(engine, session_id, wanted, now=None):
    """The view-only numbers of lesson `wanted`. When it is no longer running: ended + where its report is."""
    now = now if now is not None else time.time()
    if engine is not None and engine.running and wanted == session_id and not is_shared(engine):
        # the lesson runs but its teacher does not share it (now): "No live class right now", not "ended"
        return {"running": False, "ended": False, "session_id": wanted, "report_url": None}
    if engine is None or not engine.running or wanted != session_id:
        session = db.get_session(wanted) if wanted else None
        return {"running": False, "ended": session is not None, "session_id": wanted,
                "report_url": f"/report/{wanted}" if session is not None else None}
    snap = engine.snapshot()
    stats = snap["stats"]
    meta = engine.session_meta or {}
    return {
        "running": True, "ended": False, "session_id": session_id, "demo": snap["demo"],
        "class_name": snap["class_name"], "teacher": _teacher_name(meta.get("teacher_id")),
        "started": snap["session_start"], "elapsed_s": max(0, round(now - engine.session_start)),
        "activity": snap["activity"],
        "camera": {"connected": snap["camera"]["connected"], "fps": snap["camera"]["fps"],
                   "resolution": snap["camera"]["resolution"]},
        "stats": {key: stats.get(key) for key in ("total", "participating", "participating_pct", "engagement_pct",
                                                  "low_share_pct", "high", "medium", "low", "most_common_emotion",
                                                  "most_common_count", "emotion_counts")},
        "history": snap["history"],
        "active_alert": snap["active_alert"],
        "alerts": snap["alerts"],
        "threshold": snap["settings"]["threshold"],
    }
