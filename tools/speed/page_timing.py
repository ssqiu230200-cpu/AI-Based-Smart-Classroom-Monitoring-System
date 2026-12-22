# ============================================================
# SMART CLASSROOM - Speed plan Step 1: MEASURE every page and button (changes nothing)
#
# Runs the real dashboard (with the real AI engine loaded, no lesson) on a COPY of the database and measures:
#   A) server time: how long the laptop needs to answer each page / button (median of 5)
#   B) browser time: a real (hidden) Edge loads every page: HTML received, page ready (DOMContentLoaded),
#      everything loaded, first data from /api/... - cold (first visit) and warm (second visit)
# Login / logout / Start / Stop lesson are real clicks on the copy. Runs at BELOW-NORMAL priority.
#   python tools\speed\page_timing.py --label before
# Results: results\speed\pages_<label>.json (+ table)
# Note: the copy gets known test passwords so the tool can sign in (the real database is never touched).
# ============================================================

import argparse
import http.cookiejar
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT)
os.chdir(PROJECT)

import psutil                                                       # noqa: E402

psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)

import config                                                       # noqa: E402

PORT = 5098
BASE = f"http://127.0.0.1:{PORT}"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
OUT_FOLDER = os.path.join(PROJECT, "results", "speed")
PASSWORD = "Timing-test-1"
FETCH = {"X-Requested-With": "fetch", "Content-Type": "application/json"}
REFUSED = set()                         # pages a role may not open (answer 403) - timed anyway

TEACHER_PAGES = ["/live", "/alerts", "/model", "/camera-setup", "/settings", "/review", "/accepted",
                 "/evaluation", "/privacy"]
ADMIN_PAGES = ["/manage", "/settings", "/review", "/reports/weekly/print"]

HARNESS = """<!doctype html><meta charset="utf-8"><title>timing</title>
<iframe id="f" style="width:1400px;height:900px;border:0"></iframe>
<script>
const steps = %s;
const results = [];
function wait(ms) { return new Promise(r => setTimeout(r, ms)); }
// All times = ms after the "click" (the moment the new page was asked for), also for a switch from Live Monitor:
// then the old page first has to close (unload) - that is the time the supervisor saw as "slow or blank".
function load(url, fromInside) {
  return new Promise(resolve => {
    const frame = document.getElementById("f");
    const click = performance.timeOrigin + performance.now();
    frame.onload = async () => {
      const onload_ms = Math.round(performance.timeOrigin + performance.now() - click);
      await wait(2500);                               // let the page fetch its first data
      const w = frame.contentWindow;
      const shift = w.performance.timeOrigin - click;  // this page's clock starts this many ms after the click
      const at = (value) => (value ? Math.round(value + shift) : null);
      const nav = w.performance.getEntriesByType("navigation")[0] || {};
      const res = w.performance.getEntriesByType("resource");
      const api = res.filter(r => r.name.includes("/api/")).map(r => r.responseEnd);
      const paint = w.performance.getEntriesByType("paint").find(p => p.name === "first-contentful-paint");
      resolve({ url, server_ms: Math.round(nav.responseStart - nav.requestStart),
                html_ms: at(nav.responseEnd), first_paint_ms: paint ? at(paint.startTime) : null,
                ready_ms: at(nav.domContentLoadedEventEnd), loaded_ms: at(nav.loadEventEnd), onload_ms,
                first_api_ms: api.length ? at(Math.min(...api)) : null,
                files: res.length, kb: Math.round(res.reduce((s, r) => s + (r.transferSize || 0), nav.transferSize || 0) / 1024) });
    };
    if (fromInside) frame.contentWindow.location.href = url;   // like clicking a sidebar link on the page
    else frame.src = url;
  });
}
(async () => {
  for (const s of steps) {
    if (s.login) { await load(s.login); continue; }
    if (s.from) { await load(s.from); await wait(s.stay || 0); }     // open Live Monitor first, then switch
    const r = await load(s.url, !!s.from); r.role = s.role; r.visit = s.visit; results.push(r);
  }
  await fetch("/api/_timing_result", { method: "POST", headers: { "X-Requested-With": "fetch" }, body: JSON.stringify(results) });
})();
</script>"""


def median_ms(function, times=5):
    values = []
    for _ in range(times):
        start = time.perf_counter()
        function()
        values.append((time.perf_counter() - start) * 1000)
    return round(statistics.median(values), 1)


class Client:
    def __init__(self):
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def get(self, path):
        try:
            return self.opener.open(BASE + path, timeout=60).read()
        except urllib.error.HTTPError as error:          # e.g. 403 = this role may not open the page
            REFUSED.add(f"{path} {error.code}")
            return error.read()

    def post_form(self, path, fields):
        return self.opener.open(BASE + path, urllib.parse.urlencode(fields).encode(), timeout=60).read()

    def post_api(self, path, body=None):
        request = urllib.request.Request(BASE + path, json.dumps(body or {}).encode(), FETCH)
        return self.opener.open(request, timeout=60).read()

    def token(self, path="/login"):
        html = self.get(path).decode()
        marker = 'name="csrf_token" value="'
        return html[html.index(marker) + len(marker):].split('"')[0]

    def login(self, email, role):
        self.post_form("/login", {"csrf_token": self.token(), "email": email, "password": PASSWORD, "role": role})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", default="before")
    parser.add_argument("--no-camera", action="store_true",
                        help="never open the camera: no Start/Stop lesson and no Test camera")
    parser.add_argument("--lesson", action="store_true",
                        help="a real lesson (camera on) runs during the browser part -> Live Monitor has its video "
                             "stream, like in class (switching pages from Live Monitor)")
    parser.add_argument("--slow-internet", action="store_true",
                        help="Google Fonts never answer (like a slow or blocked school network)")
    parser.add_argument("--set", action="append", default=[], metavar="NAME=VALUE",
                        help="change one config switch for this run only (A/B test), e.g. --set FAST_PAGES=False")
    args = parser.parse_args()
    for item in args.set:                                   # only in this run's memory - config.py is not changed
        name, value = item.split("=", 1)
        setattr(config, name, eval(value, {}))
        print(f"   (this run: config.{name} = {value})")

    folder = tempfile.mkdtemp(prefix="sc_pages_")
    copy = os.path.join(folder, "copy.db")
    shutil.copy(config.REAL_DATABASE_PATH, copy)
    from web.capture_store import strip_photos
    strip_photos(copy)
    config.DATABASE_PATH = config.REAL_DATABASE_PATH = copy

    import app as dashboard
    from flask import request, session
    from web import security
    from database import db
    from web.history import SessionSaver
    db.init_db()
    users = {u["role"]: dict(u) for u in db.list_users()}
    for user in users.values():                                     # known test password (copy only)
        db.change_password(user["id"], PASSWORD)
    # the timing page shows each page inside a frame: allowed for this tool only (in memory)
    security.SECURITY_HEADERS["X-Frame-Options"] = "SAMEORIGIN"
    security.SECURITY_HEADERS["Content-Security-Policy"] = security.SECURITY_HEADERS["Content-Security-Policy"].replace(
        "frame-ancestors 'none'", "frame-ancestors 'self'")

    print("loading the real AI engine (no lesson, no camera needed)...")
    from core.engine import CameraEngine
    engine = CameraEngine(config.CAMERA_SOURCE)
    engine.listener = SessionSaver()
    dashboard.apply_settings_to_engine(engine, db.get_settings())
    dashboard.app.config["ENGINE"] = dashboard.app.config["CAMERA_ENGINE"] = engine
    db.set_students_informed(users["Teacher"]["id"], True)          # copy only: Start lesson is allowed

    browser_result = {}
    done = threading.Event()

    @dashboard.app.route("/_timing_login/<role>")
    def _timing_login(role):
        session.clear()
        session["user_id"] = users["Administrator" if role == "admin" else "Teacher"]["id"]
        session["last_seen"] = time.time()
        return "ok"

    @dashboard.app.route("/_timing")
    def _timing():
        steps = []
        for role, pages in (("teacher", TEACHER_PAGES), ("admin", ADMIN_PAGES)):
            steps.append({"login": f"/_timing_login/{role}"})
            for visit in ("cold", "warm"):
                steps += [{"url": p, "role": role, "visit": visit} for p in pages]
            # switching: Live Monitor open for 5 s (stream + timers running), then a sidebar link
            steps += [{"from": "/live", "stay": 2500, "url": p, "role": role, "visit": "switch"}
                      for p in pages if p != "/live"]
        steps.append({"login": "/logout_get_for_timing"})
        steps.append({"url": "/login", "role": "-", "visit": "cold"})
        return HARNESS % json.dumps(steps)

    @dashboard.app.route("/logout_get_for_timing")
    def _logout_for_timing():
        session.clear()
        return "ok"

    @dashboard.app.route("/api/_timing_result", methods=["POST"])
    def _timing_result():
        browser_result["pages"] = json.loads(request.data)
        done.set()
        return "ok"

    import logging
    from werkzeug.serving import make_server
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    server = make_server("127.0.0.1", PORT, dashboard.app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    # ---------------- A) server times ----------------
    print("A) server times...")
    server_times = {}
    anon = Client()
    server_times["GET /login (sign-in page)"] = median_ms(lambda: anon.get("/login"))
    teacher = Client()
    email = users["Teacher"]["email"]

    def login_once():
        c = Client()
        token = c.token()
        start = time.perf_counter()
        c.post_form("/login", {"csrf_token": token, "email": email, "password": PASSWORD, "role": "Teacher"})
        return (time.perf_counter() - start) * 1000
    server_times["POST /login (Sign in, incl. opening Live Monitor)"] = round(statistics.median([login_once() for _ in range(3)]), 1)
    teacher.login(email, "Teacher")
    for page in TEACHER_PAGES:
        server_times[f"GET {page} (teacher)"] = median_ms(lambda: teacher.get(page))
    for api in ("/api/live", "/api/alerts", "/api/coach/status", "/api/reports/weekly", "/api/classes"):
        try:
            server_times[f"GET {api}"] = median_ms(lambda: teacher.opener.open(urllib.request.Request(BASE + api, headers=FETCH), timeout=60).read())
        except Exception as error:
            server_times[f"GET {api}"] = f"error {error}"
    server_times["POST /api/labels (Hide/Show labels)"] = median_ms(lambda: teacher.post_api("/api/labels", {"show": True}))
    server_times["POST /api/model/try (Try the model)"] = median_ms(lambda: teacher.post_api("/api/model/try"), times=3)
    # Save settings (Settings & Help): the same values again (on the copy)
    saved = dict(db.get_settings())
    saved.update({"name": users["Teacher"]["name"], "email": email, "students_informed": True})
    try:
        server_times["POST /api/settings (Save settings)"] = median_ms(lambda: teacher.post_api("/api/settings", saved), times=3)
    except Exception as error:
        server_times["POST /api/settings (Save settings)"] = f"error {error}"
    classes = db.list_classes(users["Teacher"]["id"])
    body = {"class_id": classes[0]["id"]} if classes else {}
    if not args.no_camera:
        start = time.perf_counter()
        try:
            teacher.post_api("/api/session/start", body)
            server_times["POST Start lesson"] = round((time.perf_counter() - start) * 1000, 1)
        except Exception as error:
            server_times["POST Start lesson"] = f"error {error}"
        while engine.running and engine.latest_jpeg() is None and time.perf_counter() - start < 60:
            time.sleep(0.02)                                    # camera: Start -> first picture ready
        server_times["Start lesson -> first video frame (s)"] = round(time.perf_counter() - start, 2)
        time.sleep(5)
        start = time.perf_counter()
        try:
            teacher.post_api("/api/session/stop")
            server_times["POST Stop lesson"] = round((time.perf_counter() - start) * 1000, 1)
        except Exception as error:
            server_times["POST Stop lesson"] = f"error {error}"
        server_times["POST /api/camera/test (Test camera)"] = median_ms(lambda: teacher.post_api("/api/camera/test", {"camera_source": 0}), times=2)
    admin = Client()
    admin.login(users["Administrator"]["email"], "Administrator")
    for page in ADMIN_PAGES:
        server_times[f"GET {page} (admin)"] = median_ms(lambda: admin.get(page))

    def logout_once():
        c = Client()
        c.login(email, "Teacher")
        token = c.token("/settings")
        start = time.perf_counter()
        c.post_form("/logout", {"csrf_token": token})
        return (time.perf_counter() - start) * 1000
    server_times["POST /logout (Log out, incl. sign-in page)"] = round(statistics.median([logout_once() for _ in range(3)]), 1)

    # ---------------- B) browser times ----------------
    print("B) browser times (hidden Edge)...")
    if args.lesson:                     # Live Monitor gets its real video stream (camera on, nothing saved)
        teacher.post_api("/api/session/start", body)
        print("   lesson running (camera on) during the browser part")
    profile = tempfile.mkdtemp(prefix="sc_edge_")
    # --slow-internet: the font servers point to an address that never answers (10.255.255.1)
    slow = ["--host-resolver-rules=MAP fonts.googleapis.com 10.255.255.1, MAP fonts.gstatic.com 10.255.255.1"] \
        if args.slow_internet else []
    edge = subprocess.Popen([EDGE, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={profile}",
                             "--window-size=1400,900", *slow, f"{BASE}/_timing"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        psutil.Process(edge.pid).nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    except psutil.Error:
        pass
    done.wait(2400 if args.slow_internet else 900)
    edge.kill()
    if args.lesson:
        engine.stop_session()
    threads_left = threading.active_count()          # a closed video stream must free its server thread
    time.sleep(1)
    shutil.rmtree(profile, ignore_errors=True)
    server.shutdown()
    shutil.rmtree(folder, ignore_errors=True)

    result = {"label": args.label, "date": time.strftime("%Y-%m-%d %H:%M"), "server_ms": server_times,
              "refused": sorted(REFUSED), "lesson_running": args.lesson, "settings_changed": args.set,
              "slow_internet": args.slow_internet,
              "threads_after_browser": threads_left,
              "browser": browser_result.get("pages", [])}
    os.makedirs(OUT_FOLDER, exist_ok=True)
    path = os.path.join(OUT_FOLDER, f"pages_{args.label}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1)

    print("\nSERVER (ms, median)")
    for name, value in server_times.items():
        print(f"  {name:55} {value}")
    print("\nBROWSER (ms after the click): server / HTML / first paint / ready / all loaded / first data, files, KB")
    for r in result["browser"]:
        print(f"  {r['role']:8} {r['visit']:6} {r['url']:24} {r['server_ms']:6} {str(r['html_ms']):>6} "
              f"{str(r['first_paint_ms']):>6} {str(r['ready_ms']):>6} {str(r['loaded_ms']):>6} "
              f"{str(r['first_api_ms']):>6}  {r['files']:3} {r['kb']:5}")
    print("threads after the browser part:", threads_left)
    print("saved", path)


if __name__ == "__main__":
    main()
