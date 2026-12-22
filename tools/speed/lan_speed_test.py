# ============================================================
# SMART CLASSROOM - how fast does the dashboard answer when it is opened BY IP (LAN mode)?
#
# Starts a test server on a COPY of the database (capture photos removed) with the simulated class
# (no camera, no AI model, the real database is never changed), on 0.0.0.0, and opens it from the
# laptop's OWN network address (e.g. http://192.168.1.145:5097) - the same way a phone would.
#
#   python tools\speed\lan_speed_test.py --server old     the Flask development server (as before)
#   python tools\speed\lan_speed_test.py --server new     Waitress if installed (else the Flask server) + the LAN fixes
#
# Measures: page load times, /api/live (every second on Live Monitor) with the camera stream open,
# 4 devices at once, and the camera stream size per second. Results -> results/lan/<server>.json
# ============================================================

import argparse
import http.cookiejar
import json
import os
import shutil
import statistics
import sys
import tempfile
import threading
import time
import urllib.request

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT)

import config                                                       # noqa: E402

PORT = 5097
OUT = os.path.join(PROJECT, "results", "lan")


def start_server(kind):
    folder = tempfile.mkdtemp(prefix="sc_lan_")
    copy = os.path.join(folder, "copy.db")
    shutil.copy(config.REAL_DATABASE_PATH, copy)
    from web.capture_store import strip_photos
    strip_photos(copy)
    config.DATABASE_PATH = config.REAL_DATABASE_PATH = copy
    import app as dashboard
    from flask import session
    from core.demo import DemoEngine
    from database import db

    db.init_db()
    engine = DemoEngine(seed=1)
    engine.is_demo = False
    dashboard.app.config["ENGINE"] = engine
    engine.start_session()
    admin = next(u for u in db.list_users() if u["role"] == "Administrator")

    @dashboard.app.route("/_lan_login")
    def lan_login():
        session.clear()
        session["user_id"] = admin["id"]
        session["last_seen"] = time.time()
        return "ok"

    import logging
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    logging.getLogger("waitress").setLevel(logging.ERROR)
    if kind == "old":
        from werkzeug.serving import make_server
        server = make_server("0.0.0.0", PORT, dashboard.app, threaded=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        name = "Flask development server (werkzeug)"
    else:
        name = dashboard.serve(dashboard.app, "0.0.0.0", PORT, background=True)
    time.sleep(3)                                   # a few seconds of simulated lesson
    return name, folder


def opener():
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def timed(client, url, repeat=1):
    times = []
    for _ in range(repeat):
        start = time.perf_counter()
        with client.open(url, timeout=30) as answer:
            answer.read()
        times.append((time.perf_counter() - start) * 1000)
    return times


def watch_stream(base, client, seconds, result):
    """Reads the MJPEG camera stream like the Live Monitor page does; counts bytes."""
    total, start = 0, time.perf_counter()
    with client.open(base + "/video_feed", timeout=30) as stream:
        while time.perf_counter() - start < seconds:
            chunk = stream.read(16384)
            if not chunk:
                break
            total += len(chunk)
    result["kb_per_second"] = round(total / 1024 / (time.perf_counter() - start), 1)


def summary(times):
    times = sorted(times)
    return {"median_ms": round(statistics.median(times), 1),
            "p95_ms": round(times[max(0, int(len(times) * 0.95) - 1)], 1), "max_ms": round(times[-1], 1)}


def measure(address):
    base = f"http://{address}:{PORT}"
    client = opener()
    out = {"address": base}
    out["login_page_first"] = round(timed(client, base + "/login")[0], 1)
    timed(client, base + "/_lan_login")
    out["live_page"] = summary(timed(client, base + "/live", 5))
    out["css_file"] = summary(timed(client, base + "/static/css/common.css", 10))
    out["api_live_alone"] = summary(timed(client, base + "/api/live", 20))
    # with the camera stream open (as on the real Live Monitor page)
    stream = {}
    viewer = threading.Thread(target=watch_stream, args=(base, client, 12, stream))
    viewer.start()
    time.sleep(1)
    out["api_live_with_stream"] = summary(timed(client, base + "/api/live", 20))
    # 4 devices at once, each with its own login + stream + /api/live
    together, lock = [], threading.Lock()

    def device():
        own = opener()
        timed(own, base + "/_lan_login")
        streamed = {}
        t = threading.Thread(target=watch_stream, args=(base, own, 6, streamed))
        t.start()
        times = timed(own, base + "/api/live", 8)
        t.join()
        with lock:
            together.extend(times)

    devices = [threading.Thread(target=device) for _ in range(4)]
    for d in devices:
        d.start()
    for d in devices:
        d.join()
    viewer.join()
    out["api_live_4_devices"] = summary(together)
    out["stream_kb_per_second"] = stream.get("kb_per_second")
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--server", choices=("old", "new"), required=True)
    args = parser.parse_args()
    from web import phone
    address = phone.laptop_address()
    if not address:
        print("This laptop is on no local network - connect to Wi-Fi or a phone hotspot first.")
        return 1
    name, folder = start_server(args.server)
    try:
        result = {"server": name, "date": time.strftime("%Y-%m-%d %H:%M"),
                  "by_ip": measure(address), "by_127": measure("127.0.0.1")}
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, f"{args.server}.json"), "w") as f:
        json.dump(result, f, indent=2)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
