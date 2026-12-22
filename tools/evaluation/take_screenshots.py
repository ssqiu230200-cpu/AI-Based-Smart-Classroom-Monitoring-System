# ============================================================
# SMART CLASSROOM - screenshots of dashboard pages (for the report and before/after checks)
#
# Starts a private test server on a COPY of smart_classroom.db (photos removed, the real database is only
# read), signs in as the chosen account, and saves a screenshot with Microsoft Edge (headless):
#
#   python tools\evaluation\take_screenshots.py NAME PAGE [LANG] [ACCOUNT] [--capture-on] [--height 1100]
#     NAME     file name without .png, saved in results\screenshots\
#     PAGE     login, settings, live, alerts, evaluation, privacy ...
#     LANG     en (default), ckb or ms
#     ACCOUNT  admin (default) or teacher
#     --capture-on   switch the critical emotion capture on (in the copy only)
#     --running      the simulated class (core/demo.py) is in a lesson - for Live Monitor pictures; no camera used
# Example:  python tools\evaluation\take_screenshots.py login_after_ckb login ckb
# ============================================================

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT)

import config                                                       # noqa: E402

PORT = 5096
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
OUTPUT = os.path.join(PROJECT, "results", "screenshots")


def add_test_capture(db, users):
    """A finished lesson of the teacher with one capture whose photo is a cartoon face drawn in memory
    (tests/test_capture_job1.py) - never a dataset image, never a student. Only in the database copy."""
    from core.capture import crop_face, seat_position
    from tests.test_capture_job1 import drawn_classroom
    from web import capture_store
    import cv2
    teacher = users["Teacher"]
    classes = db.list_classes(teacher["id"])
    lesson = db.start_session(time.time() - 600, db.class_label(classes[0]) if classes else "Test", False,
                              teacher["id"], classes[0]["id"] if classes else None, True)
    db.end_session(lesson, time.time() - 60)
    frame, box = drawn_classroom()
    jpeg = cv2.imencode(".jpg", crop_face(frame, box, 224, 60))[1].tobytes()
    capture_store.add_capture(lesson, classes[0]["id"] if classes else None, teacher["id"], "S03", "sad", 0.82, 2, jpeg,
                              config.RETENTION_DAYS, position=seat_position(box, frame.shape[1], frame.shape[0]))


def start_server(capture_on, informed=None, classes_off=False, running=False, ask_f9=False, test_capture=False):
    folder = tempfile.mkdtemp(prefix="sc_shot_")
    copy = os.path.join(folder, "copy.db")
    shutil.copy(config.REAL_DATABASE_PATH, copy)
    from web.capture_store import strip_photos
    strip_photos(copy)                                   # the copy never keeps capture photos
    config.DATABASE_PATH = config.REAL_DATABASE_PATH = copy
    import app as dashboard
    from flask import redirect, session
    from core.demo import DemoEngine
    from database import db
    from werkzeug.serving import make_server

    db.init_db()
    db.save_capture_switch(bool(capture_on))             # the screenshot shows exactly the mode asked for (copy only)
    config.CAPTURE_CRITICAL = bool(capture_on)
    engine = DemoEngine(seed=1)
    engine.is_demo = False                               # pages look like a real camera lesson (no DEMO banner)
    dashboard.app.config["ENGINE"] = engine
    if running:                                          # --running: the simulated class is "in a lesson" (no camera)
        engine.start_session()
        time.sleep(12)                                   # a few seconds of simulated lesson for the numbers / charts
        if ask_f9:                                       # --ask-f9: the teacher pressed "Ask now · F9" (Part 1 C)
            engine.coach_ask()
    users = {u["role"]: u for u in db.list_users()}
    if informed is not None:                             # "Students were informed" for every account (copy only)
        for user in users.values():
            db.set_students_informed(user["id"], informed)
    if classes_off:                                      # "Capture allowed" off for every class (copy only)
        for c in db.list_classes():
            db.set_class_capture_allowed(c["id"], False)
    if test_capture:                                     # --test-capture: ONE capture of a DRAWN test face (copy only)
        add_test_capture(db, users)

    @dashboard.app.route("/_shot/<account>/<lang>/<path:page>")
    def shot_page(account, lang, page):
        """Signs in as the head of department or the teacher (or nobody for the Login page)."""
        session.clear()
        if page not in ("login", "privacy"):
            user = users["Administrator" if account == "admin" else "Teacher"]
            session["user_id"] = user["id"]
            session["last_seen"] = time.time()
            if page.startswith(("review", "accepted")):           # capture pages: password "entered again" (copy only)
                session["capture_auth_at"] = session["capture_seen_at"] = time.time()
            db.set_language(user["id"], lang)
        response = redirect("/" + page.replace("~", "#"))       # live~start-lesson -> /live#start-lesson
        response.set_cookie("cookie_notice", "ok")           # no cookie notice over the page
        return dashboard.set_lang_cookie(response, lang)

    import logging
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    server = make_server("127.0.0.1", PORT, dashboard.app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, folder


def screenshot(name, page, lang, account, width, height):
    os.makedirs(OUTPUT, exist_ok=True)
    target = os.path.join(OUTPUT, f"{name}.png")
    profile = tempfile.mkdtemp(prefix="sc_edge_")
    try:
        subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--no-first-run", "--hide-scrollbars",
                        f"--user-data-dir={profile}", f"--window-size={width},{height}", "--virtual-time-budget=5000",
                        f"--screenshot={target}", f"http://127.0.0.1:{PORT}/_shot/{account}/{lang}/{page}"],
                       capture_output=True, timeout=90)
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    return target


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("page")
    parser.add_argument("lang", nargs="?", default="en")
    parser.add_argument("account", nargs="?", default="admin")
    parser.add_argument("--capture-on", action="store_true")
    parser.add_argument("--informed", choices=("on", "off"), help='"Students were informed" (in the copy only)')
    parser.add_argument("--classes-off", action="store_true", help='"Capture allowed" off for every class (copy only)')
    parser.add_argument("--width", type=int, default=1400)
    parser.add_argument("--height", type=int, default=950)
    parser.add_argument("--running", action="store_true", help="simulated lesson running (copy only, no camera)")
    parser.add_argument("--ask-f9", action="store_true", help="with --running: press F9 once before the picture")
    parser.add_argument("--test-capture", action="store_true",
                        help="one capture with a DRAWN test face (copy only) - for the Review captures picture")
    args = parser.parse_args()
    server, folder = start_server(args.capture_on, None if args.informed is None else args.informed == "on",
                                  args.classes_off, args.running, args.ask_f9, args.test_capture)
    try:
        path = screenshot(args.name, args.page, args.lang, args.account, args.width, args.height)
        print("saved" if os.path.exists(path) else "NOT saved", path)
    finally:
        server.shutdown()
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    main()
