# ============================================================
# SMART CLASSROOM - all dashboard screenshots for Chapter 4 (System Implementation)
#
#   python tools\evaluation\chapter4_screenshots.py            -> results\chapter4\fig4_01_login.png ... fig4_21_live_ms.png
#
# How it works (nothing real is changed, nothing real is shown):
#   - a COPY of smart_classroom.db in a temp folder: capture photos stripped, the real lessons, captures, audit
#     rows and feedback DELETED from the copy, then the demo lessons of tools/database/seed_demo.py added (4 weeks,
#     @demo.school accounts). Every page shows the orange "DEMO - simulated data" banner.
#   - the running lesson is the simulated class of core/demo.py (silhouettes, no camera, no AI model). Only for
#     these pictures it also gets a SIMULATED head direction (so the learning states have something to show).
#   - the Review captures photos are the DRAWN test face (tests/test_capture_job1.py), never a person.
#   - "Try the model" shows FER2013 test faces: they are BLURRED in the picture.
#   - Microsoft Edge (headless) is driven through its DevTools port with a tiny WebSocket client (standard library
#     only): 1920 px wide, zoom 100 %, full page (top to bottom), or one part of a page cut out.
# The real database is only read once (copied). The temp folder is deleted at the end.
# ============================================================

import base64
import json
import os
import random
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT)

import config                                                       # noqa: E402

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
OUTPUT = os.path.join(PROJECT, "results", "chapter4")
WEB_PORT, DEBUG_PORT = 5097, 9337
WIDTH, HEIGHT = 1920, 1080
FETCH = {"X-Requested-With": "fetch"}
TEACHER_EMAIL, ADMIN_EMAIL = "aisha@demo.school", "hod@demo.school"
CAPTURE_SEATS = ("S01", "S02", "S03", "S04", "S05", "S06")   # simulated class: only the front row gives capture
#                                                              reads (faces big enough for a photo)
LONG_LOOK_AWAY = ("S05", "S11", "S17")                         # these simulated students look down / away for long


# ---------------- a very small WebSocket + DevTools client (standard library only) ----------------

class DevTools:
    def __init__(self, ws_url):
        host_port, path = ws_url[len("ws://"):].split("/", 1)
        host, port = host_port.split(":")
        self.sock = socket.create_connection((host, int(port)), timeout=120)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET /{path} HTTP/1.1\r\nHost: {host_port}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        answer = b""
        while b"\r\n\r\n" not in answer:
            answer += self.sock.recv(1024)
        if b" 101 " not in answer.split(b"\r\n")[0]:
            raise RuntimeError("DevTools WebSocket refused")
        self.next_id = 0

    def _read(self, n):
        data = b""
        while len(data) < n:
            part = self.sock.recv(n - len(data))
            if not part:
                raise ConnectionError("DevTools closed")
            data += part
        return data

    def _send_frame(self, payload, opcode=1):
        header = bytes([0x80 | opcode])
        n = len(payload)
        if n < 126:
            header += bytes([0x80 | n])
        elif n < 65536:
            header += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            header += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        self.sock.sendall(header + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def _receive(self):
        message = b""
        while True:
            first, second = self._read(2)
            opcode, n = first & 0x0F, second & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            payload = self._read(n)
            if opcode == 9:                                   # ping -> pong
                self._send_frame(payload, 10)
                continue
            if opcode == 8:
                raise ConnectionError("DevTools closed")
            message += payload
            if first & 0x80:
                return json.loads(message.decode("utf-8"))

    def call(self, method, **params):
        self.next_id += 1
        self._send_frame(json.dumps({"id": self.next_id, "method": method, "params": params}).encode())
        while True:
            message = self._receive()
            if message.get("id") == self.next_id:
                if "error" in message:
                    raise RuntimeError(f"{method}: {message['error']}")
                return message.get("result", {})

    def js(self, expression):
        result = self.call("Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True)
        return result.get("result", {}).get("value")


class Browser:
    def __init__(self):
        self.profile = tempfile.mkdtemp(prefix="sc_edge_")
        self.process = subprocess.Popen([EDGE, "--headless=new", "--disable-gpu", "--no-first-run", "--hide-scrollbars",
                                         "--force-device-scale-factor=1", f"--remote-debugging-port={DEBUG_PORT}",
                                         f"--user-data-dir={self.profile}", f"--window-size={WIDTH},{HEIGHT}",
                                         "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        url = None
        for _ in range(60):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{DEBUG_PORT}/json/list", timeout=2) as r:
                    url = next((t["webSocketDebuggerUrl"] for t in json.load(r) if t.get("type") == "page"), None)
                if url:
                    break
            except OSError:
                pass
            time.sleep(0.5)
        if not url:
            raise RuntimeError("Edge did not start")
        self.tab = DevTools(url)
        self.tab.call("Page.enable")
        self.viewport(HEIGHT)

    def viewport(self, height):
        self.tab.call("Emulation.setDeviceMetricsOverride", width=WIDTH, height=int(height), deviceScaleFactor=1,
                      mobile=False)

    def open(self, url, wait=4.0, print_media=False):
        self.viewport(HEIGHT)
        self.tab.call("Emulation.setEmulatedMedia", media="print" if print_media else "")
        self.tab.call("Page.navigate", url=url)
        time.sleep(wait)              # the Live Monitor's camera stream never "finishes loading": fixed wait

    def page_height(self):
        return self.tab.js("Math.max(document.documentElement.scrollHeight, document.body.scrollHeight)") or HEIGHT

    def save(self, name, clip=None):
        os.makedirs(OUTPUT, exist_ok=True)
        params = {"format": "png", "captureBeyondViewport": False}
        if clip:
            params["clip"] = {**clip, "scale": 1}
        data = self.tab.call("Page.captureScreenshot", **params)["data"]
        path = os.path.join(OUTPUT, f"{name}.png")
        with open(path, "wb") as f:
            f.write(base64.b64decode(data))
        print("saved", os.path.basename(path), flush=True)
        return path

    def full_page(self, name):
        """The whole page, top to bottom (the window is made as tall as the page)."""
        height = min(max(self.page_height(), HEIGHT), 16000)
        self.viewport(height)
        time.sleep(1.2)
        height = min(max(self.page_height(), HEIGHT), 16000)      # once more after the new layout
        self.viewport(height)
        time.sleep(0.8)
        return self.save(name, {"x": 0, "y": 0, "width": WIDTH, "height": height})

    def part(self, name, selectors, pad=16):
        """Only the given parts of the page (the box around all visible ones), cut out of the full-height page."""
        height = min(max(self.page_height(), HEIGHT), 16000)
        self.viewport(height)
        time.sleep(1.0)
        box = self.tab.js("""(() => { const sel = %s; let r = null;
            for (const s of sel) { const e = document.querySelector(s); if (!e || e.hidden) continue;
              const b = e.getBoundingClientRect(); if (!b.width || !b.height) continue;
              r = r ? {x1: Math.min(r.x1, b.left), y1: Math.min(r.y1, b.top), x2: Math.max(r.x2, b.right),
                       y2: Math.max(r.y2, b.bottom)} : {x1: b.left, y1: b.top, x2: b.right, y2: b.bottom}; }
            return r ? {x: r.x1 + scrollX, y: r.y1 + scrollY, w: r.x2 - r.x1, h: r.y2 - r.y1} : null; })()"""
                          % json.dumps(selectors))
        if not box:
            print("NOT found:", selectors, "- full page instead", flush=True)
            return self.full_page(name)
        return self.save(name, {"x": max(0, box["x"] - pad), "y": max(0, box["y"] - pad),
                                "width": min(WIDTH, box["w"] + 2 * pad), "height": box["h"] + 2 * pad})

    def parts_stacked(self, name, selectors, pad=16, gap=24):
        """Several parts of one page, each cut out on its own, put under each other in one picture."""
        import cv2
        import numpy as np
        pieces = []
        for i, selector in enumerate(selectors):
            path = self.part(f"_piece{i}", [selector], pad)
            pieces.append(cv2.imread(path))
            os.remove(path)
        width = max(p.shape[1] for p in pieces)
        background = pieces[0][2, 2].tolist()                      # the page colour at the corner
        rows = []
        for i, piece in enumerate(pieces):
            if piece.shape[1] < width:
                piece = cv2.copyMakeBorder(piece, 0, 0, 0, width - piece.shape[1], cv2.BORDER_CONSTANT, value=background)
            rows.append(piece)
            if i < len(pieces) - 1:
                rows.append(np.full((gap, width, 3), background, np.uint8))
        path = os.path.join(OUTPUT, f"{name}.png")
        cv2.imwrite(path, np.vstack(rows))
        print("saved", os.path.basename(path), flush=True)
        return path

    def close(self):
        try:
            self.process.terminate()
            self.process.wait(10)
        except Exception:
            pass
        shutil.rmtree(self.profile, ignore_errors=True)


# ---------------- the database copy with demo data only ----------------

LESSON_TABLES = ("records", "alerts", "insights", "session_minutes", "session_summary", "alert_suggestions",
                 "tip_feedback", "lesson_summaries", "coach_messages", "coach_checks", "real_class_checks",
                 "observer_ratings", "instant_alerts", "coach_tip_feedback")
CAPTURE_TABLES = ("critical_captures", "capture_audit_log", "capture_review_numbers", "capture_cleanup_log",
                  "lesson_consent")


def prepare_copy(folder):
    copy = os.path.join(folder, "copy.db")
    shutil.copy(config.REAL_DATABASE_PATH, copy)
    from web.capture_store import strip_photos
    strip_photos(copy)                                       # never any real capture photo in the copy
    # the copy is treated as a DEMO database: the simulated lessons (demo = 1) are shown, as in start_demo.bat
    config.DATABASE_PATH = config.REAL_DATABASE_PATH = config.DEMO_DATABASE_PATH = copy
    from database import db
    db.init_db()
    with db.connect() as c:                                  # the copy keeps no real lesson, capture or feedback
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        # the capture tables are protected by triggers (rows are never deleted in the real system): in the COPY
        # they are lifted for this clean-up only and then created again exactly as they were
        triggers = c.execute("SELECT name, sql FROM sqlite_master WHERE type = 'trigger'").fetchall()
        for name, _ in triggers:
            c.execute(f'DROP TRIGGER "{name}"')
        for table in LESSON_TABLES + CAPTURE_TABLES + ("feedback", "sessions", "weekly_sentences"):
            if table in tables:
                c.execute(f"DELETE FROM {table}")
        for _, sql in triggers:
            c.execute(sql)
    from tools.database import seed_demo
    seed_demo.add_demo_data()
    return db


def add_test_captures(db, teacher, lesson_id, class_id):
    """4 captures of the DRAWN test face (pending x2, then one answered Yes and one No through the real page API)."""
    import cv2
    from core.capture import crop_face, seat_position
    from tests.test_capture_job1 import drawn_classroom
    from web import capture_store
    frame, box = drawn_classroom()
    jpeg = cv2.imencode(".jpg", crop_face(frame, box, 224, 60))[1].tobytes()
    ids = []
    for emotion, confidence, position_box in (("sad", 0.82, box), ("fear", 0.74, (620, 300, 120, 120)),
                                              ("angry", 0.88, (1050, 120, 100, 100)), ("disgust", 0.69, (300, 150, 90, 90))):
        ids.append(capture_store.add_capture(lesson_id, class_id, teacher["id"], f"S{len(ids) + 3:02d}", emotion,
                                             confidence, 2, jpeg, config.RETENTION_DAYS,
                                             position=seat_position(position_box, 1280, 720)))
    return ids


# ---------------- the simulated class (core/demo.py) + simulated head direction ----------------

def make_engine():
    import numpy as np
    from core.demo import DemoEngine
    from core.engagement import EMOTIONS

    class Chapter4Engine(DemoEngine):
        """The demo class, shown like a camera lesson (so every panel works), with a SIMULATED head direction."""
        is_demo = False
        camera_name = "Demo classroom (simulated)"

        def __init__(self):
            super().__init__(seed=4)
            self.heads = {}
            self.head_rng = random.Random(7)
            self.last_frame = None
            self.last_read = {}

        def _simulate_emotion(self, student, lesson_time, now):
            super()._simulate_emotion(student, lesson_time, now)
            history = student.track.history
            if history and self.last_read.get(student.track.id, (0, None))[1] is not history[-1]:
                self.last_read[student.track.id] = (now, history[-1])          # a NEW read of this face

        def _draw_classroom(self, visible, states, lesson_time):
            frame = super()._draw_classroom(visible, states, lesson_time)
            self.last_frame = frame
            return frame

        def _head(self, sid, now):
            head, until = self.heads.get(sid, ("facing", 0))
            if now >= until:
                if sid in LONG_LOOK_AWAY:                                # 3 students look down / away for long
                    head = self.head_rng.choice(("down", "down", "side"))
                    until = now + self.head_rng.uniform(70, 120)
                else:
                    head = self.head_rng.choices(("facing", "side", "down"), (88, 7, 5))[0]
                    until = now + self.head_rng.uniform(15, 40)
                self.heads[sid] = (head, until)
            return head

        def _publish(self, students, jpeg, fps, latency_ms, resolution):
            now = time.time()
            for s in students:
                s["head"] = self._head(s["id"], now)
            if self.capture_watcher.active and self.last_frame is not None and self.running:
                # each face's newest simulated read (as the camera engine passes the CNN's newest read); only
                # the 3 front-row seats near the camera are big enough for a capture photo
                reads = {sid: {"time": t, "probs": np.asarray(p, dtype=float), "yaw": None}
                         for sid, (t, p) in self.last_read.items() if sid in CAPTURE_SEATS}
                try:
                    finished = self.capture_watcher.update(now, students, {s["id"] for s in students},
                                                           self.last_frame, self.activity, {}, reads)
                except Exception as problem:
                    finished = []
                    self.capture_watcher.fail(f"{type(problem).__name__}: {problem}")
                for capture in finished:                                  # a silhouette crop, never a face
                    capture["alert_number"] = None
                    self._tell("critical_capture", capture)
            super()._publish(students, jpeg, fps, latency_ms, resolution)

    return Chapter4Engine()


# ---------------- the private web server on the copy ----------------

def start_server(folder):
    db = prepare_copy(folder)
    config.CAPTURE_CRITICAL = True
    db.save_capture_switch(True)
    db.save_lan_mode(True)
    import app as dashboard
    from flask import redirect, session
    from web.history import SessionSaver
    from werkzeug.serving import make_server

    teacher, admin = db.get_user_by_email(TEACHER_EMAIL), db.get_user_by_email(ADMIN_EMAIL)
    db.set_students_informed(teacher["id"], True)
    teacher_class = db.list_classes(teacher["id"])[0]
    db.set_class_capture_allowed(teacher_class["id"], True)

    engine = make_engine()
    engine.listener = dashboard.app.config["SAVER"] = SessionSaver()
    dashboard.app.config["ENGINE"] = engine
    dashboard.app.config["TESTING"] = True
    dashboard.app.config["LAN_LISTENING"] = True                  # LAN mode shown as ON (copy only) -> QR code

    @dashboard.app.context_processor
    def chapter4_demo_banner():
        return {"demo_mode": True}                                 # every page says "DEMO - simulated data"

    @dashboard.app.route("/_ch4/<account>/<lang>/<path:page>")
    def ch4_page(account, lang, page):
        session.clear()
        if page not in ("login", "privacy"):
            user = admin if account == "admin" else teacher
            session["user_id"] = user["id"]
            session["last_seen"] = time.time()
            session["capture_auth_at"] = session["capture_seen_at"] = time.time()   # password "entered again"
            db.set_language(user["id"], lang)
        response = redirect("/" + page.replace("~", "#"))
        response.set_cookie("cookie_notice", "ok")
        return dashboard.set_lang_cookie(response, lang)

    import logging
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    server = make_server("127.0.0.1", WEB_PORT, dashboard.app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return dashboard.app, db, teacher, admin, teacher_class, server


def client_for(app, user):
    client = app.test_client()
    with client.session_transaction() as s:
        s["user_id"] = user["id"]
        s["last_seen"] = time.time()
        s["capture_auth_at"] = s["capture_seen_at"] = time.time()
    return client


def url(account, page, lang="en"):
    return f"http://127.0.0.1:{WEB_PORT}/_ch4/{account}/{lang}/{page}"


def main():
    folder = tempfile.mkdtemp(prefix="sc_ch4_")
    browser = None
    try:
        app, db, teacher, admin, teacher_class, server = start_server(folder)
        from web import lesson_report
        lessons = lesson_report.finished_lessons(teacher["id"])
        report_lesson = next((l for l in lessons if l["alerts_count"]), lessons[0])
        capture_ids = add_test_captures(db, teacher, report_lesson["id"], report_lesson["class_id"])
        teacher_client = client_for(app, teacher)
        for capture_id, answer in ((capture_ids[2], "yes"), (capture_ids[3], "no")):
            teacher_client.post(f"/api/captures/{capture_id}/review", headers=FETCH, json={"answer": answer})

        browser = Browser()
        browser.open(url("teacher", "login"), wait=3)
        browser.save("fig4_01_login", {"x": 0, "y": 0, "width": WIDTH, "height": HEIGHT})
        # Review pages BEFORE the simulated lesson (its silhouette captures would fill the page): the 4 test-face cases
        browser.open(url("teacher", "review"), wait=4)
        browser.full_page("fig4_11_review_teacher")
        browser.open(url("admin", "review"), wait=4)
        browser.full_page("fig4_12_review_status_admin")

        # ---- a lesson of the simulated class, started the normal way (class + capture chosen) ----
        start = teacher_client.post("/api/session/start", headers=FETCH,
                                    json={"class_id": teacher_class["id"], "capture": True, "activity": "lecture"})
        print("lesson started:", start.status_code, flush=True)
        time.sleep(115)                                     # into the "boring part" of the demo (alert + instant)
        teacher_client.post("/api/coach/ask", headers=FETCH, json={})      # F9 "Ask now"
        browser.open(url("teacher", "live"), wait=9)
        browser.full_page("fig4_02_live_monitor")
        browser.parts_stacked("fig4_03_ai_coach_f9", ["#f9-panel", "#ai-coach"])
        browser.part("fig4_04_instant_alert", ["#instant-banner", "#alert-banner"])
        browser.part("fig4_05_learning_states", ["#aic-states"], pad=40)
        browser.part("fig4_06_capture_status", ["#capture-panel"])
        browser.open(url("teacher", "alerts"), wait=5)
        browser.full_page("fig4_07_alerts")
        browser.open(url("admin", "health"), wait=8)          # during the lesson: camera + speed numbers filled in
        browser.part("fig4_16b_lan_mode_qr", [".health-lan"])
        browser.full_page("fig4_17_system_health")
        for lang, number in (("ckb", 20), ("ms", 21)):
            browser.open(url("teacher", "live", lang), wait=8)
            browser.full_page(f"fig4_{number}_live_{lang}")
        teacher_client.post("/api/session/stop", headers=FETCH, json={})

        browser.open(url("teacher", "records"), wait=4)
        browser.full_page("fig4_08_records")
        page = f"report/{report_lesson['id']}"
        browser.open(url("teacher", page), wait=5)
        browser.full_page("fig4_09a_lesson_report")
        browser.open(url("teacher", page), wait=5, print_media=True)
        browser.full_page("fig4_09b_lesson_report_pdf")
        browser.open(url("teacher", "records/my-week"), wait=4)
        browser.full_page("fig4_10_my_weekly_summary")
        browser.open(url("admin", "records/department-week"), wait=4)
        browser.full_page("fig4_13_department_weekly")
        browser.open(url("teacher", "model"), wait=5)
        browser.full_page("fig4_14_ai_model")
        browser.tab.js("document.getElementById('try-btn') && document.getElementById('try-btn').click()")
        for _ in range(120):                                # the first run loads the model (slow laptop)
            time.sleep(1)
            if browser.tab.js("document.querySelectorAll('#try-grid img').length"):
                break
        time.sleep(2)
        browser.tab.js("document.querySelectorAll('#try-grid img').forEach(i => i.style.filter = 'blur(5px)')")
        time.sleep(0.5)
        browser.part("fig4_15_try_the_model", ["#try-btn", "#try-grid"], pad=28)
        browser.open(url("teacher", "camera-setup"), wait=4)
        browser.full_page("fig4_16a_camera_setup")
        browser.open(url("admin", "manage"), wait=4)
        browser.full_page("fig4_18_manage_teachers")
        browser.open(url("teacher", "settings"), wait=4)
        browser.full_page("fig4_19_settings_help")
        server.shutdown()
    finally:
        if browser:
            browser.close()
        try:
            from app import app as dashboard_app
            engine = dashboard_app.config.get("ENGINE")
            if engine and engine.running:
                engine.stop_session()
        except Exception:
            pass
        shutil.rmtree(folder, ignore_errors=True)


def real_trial():
    """--real-trial: the student's REAL capture test (real lessons + real captures), on a temporary COPY of the
    database. Photos stay encrypted in the copy and are shown ONLY blurred (the server's 16 x 16 blur, plus an
    extra blur in the picture); "Show" is never pressed, so no sharp photo is ever opened or logged.
    The copy is deleted at the end. No DEMO banner: these are real numbers."""
    folder = tempfile.mkdtemp(prefix="sc_ch4_real_")
    browser = None
    try:
        copy = os.path.join(folder, "copy.db")
        shutil.copy(config.REAL_DATABASE_PATH, copy)
        config.DATABASE_PATH = config.REAL_DATABASE_PATH = copy
        config.CAPTURE_CRITICAL = True
        from database import db
        db.init_db()
        with db.connect() as c:
            lesson = c.execute("SELECT s.id, s.teacher_id FROM sessions s JOIN critical_captures k ON k.lesson_id = s.id "
                               "GROUP BY s.id ORDER BY COUNT(*) DESC, s.id DESC LIMIT 1").fetchone()
        teacher = db.get_user(lesson["teacher_id"])
        admin = next(u for u in db.list_users() if u["role"] == "Administrator")
        import app as dashboard
        from core.demo import DemoEngine
        from flask import redirect, session
        from werkzeug.serving import make_server
        engine = DemoEngine(seed=1)
        engine.is_demo = False                                    # no lesson runs; only pages of saved data
        dashboard.app.config["ENGINE"] = engine

        @dashboard.app.route("/_ch4/<account>/<lang>/<path:page>")
        def ch4_real_page(account, lang, page):
            session.clear()
            user = admin if account == "admin" else teacher
            session["user_id"] = user["id"]
            session["last_seen"] = time.time()
            session["capture_auth_at"] = session["capture_seen_at"] = time.time()
            response = redirect("/" + page)
            response.set_cookie("cookie_notice", "ok")
            return dashboard.set_lang_cookie(response, lang)

        import logging
        logging.getLogger("werkzeug").setLevel(logging.ERROR)
        server = make_server("127.0.0.1", WEB_PORT, dashboard.app, threaded=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = Browser()
        extra_blur = "document.querySelectorAll('img').forEach(i => { if (i.src.includes('/captures/')) i.style.filter = 'blur(22px) saturate(0.6)'; })"
        for name, account, page in (("fig4_22_real_trial_review_teacher", "teacher", "review"),
                                    ("fig4_23_real_trial_review_admin", "admin", "review")):
            browser.open(url(account, page), wait=5)
            browser.tab.js(extra_blur)
            time.sleep(0.5)
            browser.full_page(name)
        browser.open(url("teacher", f"report/{lesson['id']}"), wait=5)
        browser.full_page("fig4_24_real_trial_lesson_report")
        server.shutdown()
    finally:
        if browser:
            browser.close()
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    if "--real-trial" in sys.argv:
        real_trial()
    else:
        main()
