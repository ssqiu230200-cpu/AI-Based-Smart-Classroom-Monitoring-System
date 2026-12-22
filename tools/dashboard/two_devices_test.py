# ============================================================
# SMART CLASSROOM - Teacher on the laptop + Head of Department on an iPhone screen, at the same time (v1.4.0)
#
#   python tools\dashboard\two_devices_test.py delay        the real engine (YuNet + CNNs) on a simulated 10 FPS camera:
#       - a time code is painted into every camera picture; both browsers read it back from the picture they SHOW,
#         so the delay camera -> screen is measured for the laptop and for the phone screen
#       - face detections and CNN runs are counted without and with the phone (watching must add nothing)
#       - the head of department's own camera on the laptop: start, faces, stop, report; never during a teacher's lesson
#   python tools\dashboard\two_devices_test.py screens OUT  the simulated class (drawn figures): pictures of both devices in the
#       same lesson and of the phone pages at 375 / 390 / 430 px + a check that no page is wider than the screen
#
# The phone is Chrome with an iPhone's screen size and touch, opened through the laptop's LAN address like a real phone.
# It is NOT Safari on a real iPhone. Works on a temporary COPY of the database with placeholder names.
# Nothing of the "delay" run is saved as a picture. Uses the installed Google Chrome.
# ============================================================

import json
import os
import shutil
import sqlite3
import statistics
import sys
import tempfile
import time

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [PROJECT, os.path.join(PROJECT, "tools", "camera")]      # synthetic_classroom.py (v1.4.4 tools\camera)
os.chdir(PROJECT)
from cryptography.fernet import Fernet                              # noqa: E402
os.environ["CAPTURE_KEY"] = Fernet.generate_key().decode()          # never the real key

import cv2                                                          # noqa: E402
import numpy as np                                                  # noqa: E402

import config                                                       # noqa: E402

PORT = 5096
BITS, BLOCK, WRAP = 20, 40, 2 ** 20                                 # time code: 20 blocks of 40 px = ms modulo 17 minutes
IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
          "Version/17.5 Mobile/15E148 Safari/604.1")
READ_CODE = """(id) => { const img = document.getElementById(id); if (!img || !img.naturalWidth) return null;
  const c = document.createElement('canvas'); const s = img.naturalWidth / 1280; c.width = img.naturalWidth;
  c.height = Math.ceil(%d * s); const x = c.getContext('2d'); x.drawImage(img, 0, 0); let v = 0;
  for (let i = 0; i < %d; i++) { const p = x.getImageData(Math.floor((i + 0.5) * %d * s), Math.floor(%d * s / 2), 1, 1).data;
    v = v * 2 + (p[0] > 127 ? 1 : 0); }
  return ((Date.now() %% %d) - v + %d) %% %d; }""" % (BLOCK, BITS, BLOCK, BLOCK, WRAP, WRAP, WRAP)
NO_CAMERA = """window.__cameraAsked = 0; if (navigator.mediaDevices) { const f = () => { window.__cameraAsked++; return Promise.reject(); };
  navigator.mediaDevices.getUserMedia = f; }"""


class TimedCamera:
    """1280 x 720 pictures at 10 per second (what the W6 webcam gives), with the time code at the top."""

    unplugged = False                     # True = like pulling the USB cable (read fails until it is plugged in again)

    def __init__(self, picture):
        self.picture, self.next = picture, time.perf_counter()

    def read(self):
        if TimedCamera.unplugged:
            time.sleep(0.1)
            return False, None
        time.sleep(max(0, self.next - time.perf_counter()))
        self.next = max(self.next + 0.1, time.perf_counter() - 0.05)
        frame, code = self.picture.copy(), int(time.time() * 1000) % WRAP
        for i in range(BITS):
            frame[0:BLOCK, i * BLOCK:(i + 1) * BLOCK] = 255 if code >> (BITS - 1 - i) & 1 else 0
        return True, frame

    def isOpened(self):
        return True

    def get(self, _):
        return 0

    def set(self, *_):
        return True

    def release(self):
        pass


def start_server(engine, folder):
    """The real dashboard on a copy of the database, reachable by the LAN address."""
    import app as dashboard
    from flask import request, session
    from database import db
    from web.history import SessionSaver
    engine.listener = saver = SessionSaver()
    dashboard.app.config.update(ENGINE=engine, SAVER=saver, LAN_LISTENING=True, LAN_ALLOWED=True)
    people = {"teacher": next(u for u in db.list_users() if u["role"] == "Teacher"),
              "head": next(u for u in db.list_users() if db.is_admin(u))}

    @dashboard.app.route("/_test_login")                             # this tool only
    def _test_login():
        session.clear()
        session["user_id"], session["last_seen"] = people[request.args["as"]]["id"], time.time()
        return "ok"
    dashboard.serve(dashboard.app, "0.0.0.0", PORT, background=True)
    time.sleep(1)
    return people


def copy_database(folder):
    copy = os.path.join(folder, "copy.db")
    source, target = sqlite3.connect(f"file:{config.REAL_DATABASE_PATH}?mode=ro", uri=True), sqlite3.connect(copy)
    source.backup(target)
    source.close()
    for uid, role in target.execute("SELECT id, role FROM users").fetchall():
        target.execute("UPDATE users SET name = ?, email = ? WHERE id = ?", (f"{role} {uid}", f"{role.lower()}{uid}@test.local", uid))
    target.execute("UPDATE classes SET course_name = 'Class ' || id")
    target.commit()
    target.close()
    from web.capture_store import strip_photos
    strip_photos(copy)                                               # no capture photo in the copy
    config.DATABASE_PATH = config.REAL_DATABASE_PATH = copy
    from database import db
    db.init_db()


def devices(p):
    from web import phone
    browser = p.chromium.launch(channel="chrome", headless=True)
    laptop, mobile = f"http://127.0.0.1:{PORT}", f"http://{phone.laptop_address()}:{PORT}"
    cookies = lambda url: [{"name": "cookie_notice", "value": "ok", "url": url}]          # noqa: E731
    teacher = browser.new_context(viewport={"width": 1440, "height": 900})
    teacher.add_cookies(cookies(laptop))

    def iphone(width=390, height=844):
        c = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=2, is_mobile=True,
                                has_touch=True, user_agent=IPHONE)
        c.add_cookies(cookies(mobile))
        c.add_init_script(NO_CAMERA)
        page = c.new_page()
        page.goto(mobile + "/_test_login?as=head")
        return page
    page = teacher.new_page()
    page.goto(laptop + "/_test_login?as=teacher")
    return browser, laptop, mobile, page, iphone


def start_lesson(page, base, class_id=None):
    page.goto(base + "/live")
    page.click("#session-btn")
    page.wait_for_selector("#class-dialog[open]")
    if class_id:
        page.select_option("#class-select", str(class_id))
    page.click("#class-start")


def wait_until(page, expression, seconds):
    """Asks again until the expression is true (the dashboard's security policy forbids Playwright's own way)."""
    end = time.time() + seconds
    while not page.evaluate(expression):
        if time.time() > end:
            raise TimeoutError(expression)
        time.sleep(0.2)


def summary(values):
    ordered = sorted(values)
    return {"median_ms": round(statistics.median(ordered)), "p95_ms": round(ordered[int(len(ordered) * 0.95) - 1]),
            "max_ms": round(ordered[-1]), "samples": len(ordered)}


def delay_test():
    from playwright.sync_api import sync_playwright
    import synthetic_classroom as sim
    import core.engine as E
    picture = sim.graded_classroom(seed=0)[0]
    E.open_camera = lambda _source: TimedCamera(picture)
    engine = E.CameraEngine(0)
    count = {"detect": 0, "cnn": 0, "pictures": 0}

    def counted(name, function):
        def wrapper(*a, **k):
            count[name] += 1
            return function(*a, **k)
        return wrapper
    engine.detector.detect = counted("detect", engine.detector.detect)
    engine.classifier.predict = counted("cnn", engine.classifier.predict)
    engine._publish = counted("pictures", engine._publish)
    start_server(engine, None)
    result = {"date": time.strftime("%Y-%m-%d %H:%M"), "camera": "simulated, 1280x720, 10 FPS, 25 faces",
              "phone": "Chrome with an iPhone 390 px screen over the LAN address (not a real iPhone)"}

    def measure(pages, seconds):
        before, t0 = dict(count), time.time()
        if not pages:
            time.sleep(seconds)
        seen = {name: [] for name, _, _ in pages}
        while time.time() - t0 < seconds:
            for name, page, image in pages:
                value = page.evaluate(READ_CODE, image)
                if value is not None and value < 60000:
                    seen[name].append(value)
            time.sleep(0.05)
        span = time.time() - t0
        n = {k: count[k] - before[k] for k in count}
        pictures = max(n["pictures"], 1)
        return {"fps": round(n["pictures"] / span, 1), "detections_per_picture": round(n["detect"] / pictures, 2),
                "cnn_runs_per_picture": round(n["cnn"] / pictures, 2),
                "delay_camera_to_screen": {k: summary(v) for k, v in seen.items() if v}}

    try:
        run_scenarios(result, engine, measure)
    finally:
        engine.stop_session()
        print(json.dumps(result, indent=1, ensure_ascii=False))
        os.makedirs("results/lan", exist_ok=True)
        with open("results/lan/two_devices_v140.json", "w", encoding="utf-8") as f:
            json.dump(result, f, indent=1, ensure_ascii=False)


def run_scenarios(result, engine, measure):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser, laptop, _, teacher, iphone = devices(p)
        start_lesson(teacher, laptop)
        wait_until(teacher, "document.getElementById('camera-img').naturalWidth > 0", 30)
        time.sleep(4)
        result["teacher_alone"] = measure([("laptop", teacher, "camera-img")], 10)
        phone = iphone()
        phone.goto(phone.url.split("/_test")[0] + "/records/department-week")
        phone.click("#watch-live")                                   # = the Live Monitor in "Watch Live Class" mode
        wait_until(phone, "document.getElementById('camera-img').naturalWidth > 0", 30)
        time.sleep(3)
        result["phone_page"] = phone.url.split(":" + str(PORT))[-1]
        result["teacher_and_phone"] = measure([("laptop", teacher, "camera-img"), ("phone", phone, "camera-img")], 12)
        result["teacher_sees_viewing_notice"] = teacher.is_visible("#hod-viewing")
        result["phone_has_no_controls"] = not any(phone.is_visible(s) for s in ("#session-btn", "#activity", "#labels-btn"))
        # a second Head of Department browser on the laptop (scenario 3), watching the same lesson
        head_view = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
        head_view.goto(laptop + "/_test_login?as=head")
        head_view.goto(laptop + "/live?mode=watch")
        wait_until(head_view, "document.getElementById('camera-img').naturalWidth > 0", 30)
        result["laptop_head_has_no_controls"] = not head_view.is_visible("#session-btn")
        same = []
        for _ in range(10):                                         # the three pages read the same second
            numbers = [page.evaluate("fetch('/api/live').then(r => r.json()).then(d => [d.stats.total, d.stats.engagement_pct, JSON.stringify(d.stats.emotion_counts)])")
                       for page in (teacher, head_view, phone)]
            if numbers[0] == numbers[1] == numbers[2]:
                same = numbers[0]
                break
            time.sleep(0.3)
        result["same_numbers_teacher_head_phone"] = {"faces": same[0], "engagement_pct": round(same[1], 1),
                                                     "emotion_counts": json.loads(same[2])} if same else "differed"
        result["phone_camera_requests"] = phone.evaluate("window.__cameraAsked")
        post = "([u, b]) => fetch(u, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Requested-With': 'fetch'}, body: JSON.stringify(b)}).then(r => r.status)"
        result["phone_refused"] = {u: phone.evaluate(post, [u, {}]) for u in
                                   ("/api/session/start", "/api/session/stop", "/api/camera/source", "/api/camera/test")}
        # closing the viewers never stops the teacher's camera (scenario 7)
        phone.context.close()
        head_view.context.close()
        time.sleep(10)
        result["teacher_lesson_after_viewers_closed"] = {"running": engine.running,
                                                         "pictures_still_coming": measure([], 3)["fps"] > 0}
        # the head of department on the LAPTOP: may not interrupt the teacher ...
        head = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
        head.goto(laptop + "/_test_login?as=head")
        head.goto(laptop + "/live")
        result["head_start_during_teachers_lesson"] = head.evaluate(post, ["/api/session/start", {"class_id": 1}])
        teacher.click("#session-btn")
        teacher.wait_for_url("**/report/*", timeout=20000)
        # ... and teaches with the laptop's camera when it is free
        head.goto(laptop + "/records/department-week")
        head.click("#my-camera")                                       # = the Live Monitor in "Open My Camera" mode
        head.click("#session-btn")
        wait_until(head, "document.getElementById('class-dialog').open", 10)
        head.select_option("#class-select", "2")
        head.click("#class-start")
        wait_until(head, "Number(document.getElementById('kpi-students').textContent) > 0", 30)
        own = {"class": head.inner_text("#class-name"), "faces": head.inner_text("#kpi-students"),
               "engagement": head.inner_text("#kpi-engagement")}
        head.click("#session-btn")
        head.wait_for_url("**/report/*", timeout=20000)
        result["head_own_camera"] = {**own, "report_opened": True}
        # scenario 10: the camera is lost (cable) and comes back; then a new lesson after Stop - the picture returns
        start_lesson(teacher, laptop)
        wait_until(teacher, "document.getElementById('camera-img').naturalWidth > 0", 30)
        TimedCamera.unplugged = True
        time.sleep(4)
        lost = teacher.is_visible("#camera-problem")
        TimedCamera.unplugged = False
        time.sleep(5)
        back = measure([("laptop", teacher, "camera-img")], 4)
        result["camera_unplugged_and_back"] = {"problem_shown": lost, "fps_after": back["fps"],
                                               "picture_after": bool(back["delay_camera_to_screen"])}
        teacher.click("#session-btn")
        teacher.wait_for_url("**/report/*", timeout=20000)
        start_lesson(teacher, laptop)
        wait_until(teacher, "document.getElementById('camera-img').naturalWidth > 0", 30)
        result["picture_after_stop_and_new_start"] = True
        teacher.click("#session-btn")
        teacher.wait_for_url("**/report/*", timeout=20000)       # the lesson is saved before the test ends
        browser.close()


PHONE_PAGES = [("home", "/records/department-week"), ("watch_live_class", "/hod/live"), ("live_class", None),
               ("records", "/records"), ("live_monitor_watch", "/live?mode=watch"), ("alerts", "/alerts"), ("system_health", "/health"), ("settings", "/settings"),
               ("ai_model", "/model"), ("manage", "/manage"), ("setup", "/setup")]


def screens(out):
    from playwright.sync_api import sync_playwright
    from core.demo import DemoEngine
    os.makedirs(out, exist_ok=True)
    engine = DemoEngine(seed=1)
    start_server(engine, None)
    wide = []
    with sync_playwright() as p:
        browser, laptop, mobile, teacher, iphone = devices(p)
        first = iphone()
        first.goto(mobile + "/live?mode=watch")
        time.sleep(1)
        first.screenshot(path=os.path.join(out, "phone_390_no_live_class.png"))
        start_lesson(teacher, laptop)
        time.sleep(14)
        for width, height in ((375, 667), (390, 844), (430, 932)):
            page = first if width == 390 else iphone(width, height)
            for name, path in PHONE_PAGES:
                if path:
                    page.goto(mobile + path)
                    time.sleep(1.5)
                else:                                                # the old view page of one lesson (still there)
                    page.goto(mobile + "/hod/live")
                    page.goto(mobile + "/api/hod/live")
                    lesson = json.loads(page.inner_text("body"))["classes"][0]["session_id"]
                    page.goto(mobile + f"/hod/live?session={lesson}")
                    wait_until(page, "document.getElementById('hod-video').naturalWidth > 0", 20)
                    time.sleep(2.5)
                extra = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                if extra > 0:
                    wide.append((width, name, extra))
                if width == 390 or name in ("home", "live_class"):
                    page.screenshot(path=os.path.join(out, f"phone_{width}_{name}.png"), full_page=name == "live_class")
            if width == 390:
                page.goto(mobile + "/records/department-week")
                page.click("#menu-btn")
                page.screenshot(path=os.path.join(out, "phone_390_menu.png"))
                # both devices in the same second
                page.goto(mobile + "/live?mode=watch")
                wait_until(page, "document.getElementById('camera-img').naturalWidth > 0", 20)
                time.sleep(3)
                page.screenshot(path=os.path.join(out, "same_lesson_phone.png"), full_page=True)
                teacher.screenshot(path=os.path.join(out, "same_lesson_teacher.png"), full_page=True)
        head = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
        head.goto(laptop + "/_test_login?as=head")
        for name, path in (("home", "/records/department-week"), ("open_my_camera_mode", "/live?mode=camera")):
            head.goto(laptop + path)
            time.sleep(2)
            head.screenshot(path=os.path.join(out, f"laptop_head_{name}.png"))
        head.goto(laptop + "/live?mode=watch")
        time.sleep(4)
        head.screenshot(path=os.path.join(out, "same_lesson_head_laptop.png"), full_page=True)
        browser.close()
    engine.stop_session()
    print("pages wider than the phone screen:", wide or "none")


if __name__ == "__main__":
    temporary = tempfile.mkdtemp(prefix="sc_two_devices_")
    try:
        copy_database(temporary)
        screens(sys.argv[2]) if sys.argv[1:2] == ["screens"] else delay_test()
    finally:
        shutil.rmtree(temporary, ignore_errors=True)
