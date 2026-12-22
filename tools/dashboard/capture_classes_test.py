# ============================================================
# SMART CLASSROOM - does Capture work in EVERY class? (v1.4.0)
#
# Goes through the real chain for each class of the database, one after the other:
#   head of department switches "Capture allowed" -> the class's own teacher signs in -> /api/classes (the box in the
#   Start window) -> /api/session/start with the capture box ticked -> camera loop -> YuNet -> CNNs -> capture rule
#   -> encrypted photo in the capture table -> audit log.
# Then the gates: class switched off = no capture there (and still possible in the others), box not ticked = none.
#
# Safe: works on a temporary COPY of the database (deleted at the end) with a throwaway photo key. The camera is
# simulated with FER2013 test faces, in memory. The emotion thresholds are the saved ones; nothing is changed.
#   python tools\dashboard\capture_classes_test.py            (about 1 minute)
# ============================================================

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from datetime import datetime

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [PROJECT, os.path.join(PROJECT, "tools", "speed")]       # capture_fps_test.py (v1.4.4 tools\speed)
os.chdir(PROJECT)

from cryptography.fernet import Fernet                              # noqa: E402
os.environ["CAPTURE_KEY"] = Fernet.generate_key().decode()          # never the real key

import config                                                       # noqa: E402

FETCH = {"X-Requested-With": "fetch"}


class FakeCamera:
    """The same classroom picture again and again (memory only)."""

    def __init__(self, picture):
        self.picture = picture

    def read(self):
        time.sleep(0.03)
        return True, self.picture.copy()

    def isOpened(self):
        return True

    def get(self, _):
        return 0

    def set(self, *_):
        return True

    def release(self):
        pass


def days_kept(capture):
    """Days between the capture and its planned deletion, from the saved dates."""
    captured, deleted = (datetime.strptime(capture[k], "%Y-%m-%dT%H:%M:%SZ") for k in ("captured_at", "delete_after"))
    return (deleted - captured).total_seconds() / 86400


def main():
    folder = tempfile.mkdtemp(prefix="sc_capture_")
    copy = os.path.join(folder, "copy.db")
    source = sqlite3.connect(f"file:{config.REAL_DATABASE_PATH}?mode=ro", uri=True)
    target = sqlite3.connect(copy)
    source.backup(target)
    source.close(), target.close()
    config.DATABASE_PATH = config.REAL_DATABASE_PATH = copy

    from capture_fps_test import classroom_picture
    picture = classroom_picture(10)
    import core.engine as engine_module
    engine_module.open_camera = lambda _source: FakeCamera(picture)
    import app as dashboard
    from database import db
    from web import capture_service, capture_store
    from web.history import SessionSaver
    db.init_db()
    engine = engine_module.CameraEngine(0)
    saver = engine.listener = SessionSaver()
    dashboard.app.config.update(ENGINE=engine, CAMERA_ENGINE=engine, SAVER=saver, TESTING=True)
    head = next(u for u in db.list_users() if db.is_admin(u))

    def client(user_id):
        c = dashboard.app.test_client()
        with c.session_transaction() as s:
            s["user_id"], s["last_seen"] = user_id, time.time()
        return c

    admin = client(head["id"])
    classes = db.list_classes()
    saved = {c["id"]: bool(c["capture_allowed"]) for c in classes}
    thresholds = capture_store.thresholds_now()
    print("Main switch (department):", db.get_capture_switch(), "| thresholds:", thresholds)
    print("Before:", {c["course_code"]: {"teacher": c["teacher_id"], "capture_allowed": saved[c["id"]],
                                         "teacher ticked 'Students were informed'": bool(db.students_informed_for(
                                             db.get_user(c["teacher_id"])))} for c in classes})
    if not db.get_capture_switch():
        admin.post("/api/capture/switch", json={"on": True}, headers=FETCH)

    def lesson(c, tick=True, seconds=20):
        """One lesson of this class by its own teacher. Returns (box usable, start answer, captures)."""
        teacher = client(c["teacher_id"])
        box = next(x for x in teacher.get("/api/classes").get_json() if x["id"] == c["id"])["capture_allowed"]
        answer = teacher.post("/api/session/start", json={"class_id": c["id"], "capture": tick}, headers=FETCH)
        if answer.status_code != 200:
            return box, answer.get_json()["message"], []
        end = time.time() + seconds
        while time.time() < end and not capture_store.list_captures(lesson_id=saver.session_id):
            time.sleep(0.5)
        lesson_id = saver.session_id
        teacher.post("/api/session/stop", json={}, headers=FETCH)
        capture_service.WORKER.wait()
        return box, "started", capture_store.list_captures(lesson_id=lesson_id)

    result = {}
    for c in classes:
        code = c["course_code"]
        row = result[code] = {"as_saved": lesson(c, seconds=15)[1]}
        # all gates satisfied the normal way: the head allows the class, the teacher ticks "Students were informed"
        admin.post(f"/api/capture/class/{c['id']}", json={"allowed": True}, headers=FETCH)
        client(c["teacher_id"]).post("/api/students-informed", json={"on": True}, headers=FETCH)
        box, state, captures = lesson(c)
        # the photo opens with the right key only: readable now, not readable with another key
        photo = capture_store.get_photo(captures[0]["id"]) if captures else None
        right_key, os.environ["CAPTURE_KEY"] = os.environ["CAPTURE_KEY"], Fernet.generate_key().decode()
        locked = capture_store.get_photo(captures[0]["id"]) is None if captures else False
        os.environ["CAPTURE_KEY"] = right_key
        row.update({"box_usable": box, "lesson": state, "captures": len(captures),
                    "right_class": all(x["class_id"] == c["id"] and x["teacher_id"] == c["teacher_id"] for x in captures),
                    "photo_encrypted": bool(photo) and locked,
                    "deleted_after_days": sorted({days_kept(x) for x in captures}),
                    "box_not_ticked": len(lesson(c, tick=False, seconds=4)[2])})
        admin.post(f"/api/capture/class/{c['id']}", json={"allowed": False}, headers=FETCH)
        box, _, captures = lesson(c, seconds=4)
        row["switched_off"] = {"box_usable": box, "captures": len(captures)}
        print(code, json.dumps(row), flush=True)
    changed = capture_store.thresholds_now() != thresholds
    print("Audit log chain OK:", capture_store.verify_audit_log()["ok"], "| thresholds changed:", changed)
    engine.stop_session()
    shutil.rmtree(folder, ignore_errors=True)
    return result


if __name__ == "__main__":
    main()
