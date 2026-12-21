# ============================================================
# SMART CLASSROOM - Speed plan Step 1: MEASURE the live system (changes nothing)
#
# Runs the REAL camera engine (W6 + YuNet + my CNNs) for some minutes, on a COPY of the database,
# with the dashboard server inside this tool, and measures:
#   - camera FPS (camera alone), AI loop FPS, how often the CNN runs, display FPS (what a browser receives)
#   - time per part: capture, YuNet (+ tiles), tracker, quality gate, CNN, drawing, JPEG, publish/database
#   - frames waiting in the camera queue and the estimated delay camera -> screen
#   - CPU % (this program, whole laptop, browser), RAM over time (memory leak?), /api/live answer time
# No picture is saved: frames stay in memory exactly like in the dashboard. Runs at BELOW-NORMAL priority.
#
# Close the dashboard first (only one program can use the camera). Then:
#   python tools\live_profile.py --minutes 10 --label before
# Optional, to include the browser: while it runs open  http://127.0.0.1:5097/_prof  in Chrome (Live Monitor).
# Results: results\speed\live_<label>.json  (+ a table printed at the end)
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
from collections import defaultdict

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT)
os.chdir(PROJECT)

import psutil                                                       # noqa: E402

ME = psutil.Process()
ME.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)        # keep the laptop usable while measuring

import config                                                       # noqa: E402

PORT = 5097
OUT_FOLDER = os.path.join(PROJECT, "results", "speed")
pc = time.perf_counter

# ---------------- collected numbers ----------------
per_frame = defaultdict(list)          # part -> ms per frame
current = defaultdict(float)           # this frame's parts (summed)
counts = defaultdict(int)
backlog = []                           # frames already waiting in the camera queue (probe every few seconds)
last_read_end = [0.0]
samples = []                           # CPU / RAM every 5 s
api_times = []                         # /api/live answer time (ms)
display = {"frames": 0, "bytes": 0, "first": None, "last": None, "gaps": []}
cnn_moments = []
dropped = [None]                       # Step 2 reader: pictures dropped because the AI was busy (= never old)


thread_errors = []


def report_thread_error(info):
    """An error that ends a background thread (e.g. the camera loop) is printed AND saved in the results."""
    import traceback
    text = "".join(traceback.format_exception(info.exc_type, info.exc_value, info.exc_traceback))
    thread_errors.append({"thread": info.thread.name if info.thread else "?", "minute": round(
        (time.monotonic() - STARTED) / 60, 1), "error": text[-3000:]})
    print(f"\n!!! ERROR in thread {info.thread.name if info.thread else '?'}:\n{text}", flush=True)


STARTED = time.monotonic()
threading.excepthook = report_thread_error


def timed(name, function):
    """Wraps a function: adds its time (ms) to this frame's part `name`."""
    def wrapper(*args, **kwargs):
        start = pc()
        try:
            return function(*args, **kwargs)
        finally:
            current[name] += (pc() - start) * 1000
            counts[name] += 1
    return wrapper


class TimedCamera:
    """The real camera, with the read time measured and a queue probe every PROBE_SECONDS."""
    PROBE_SECONDS = 5

    def __init__(self, camera):
        self.camera = camera
        self.next_probe = time.monotonic() + 10

    def read(self):
        # (queue probe switched off: with DirectShow grab() never waits, so it always counted 60 - not a real queue.
        #  DirectShow keeps only the newest picture; the delay is measured as "frame age" instead.)
        start = pc()
        ok, frame = self.camera.read()
        current["capture"] += (pc() - start) * 1000
        last_read_end[0] = pc()
        return ok, frame

    def __getattr__(self, name):
        return getattr(self.camera, name)


def waiting_frames(camera, limit=60):
    """How many pictures were already waiting? grab() returns at once for a waiting picture and has to wait
    (one frame time) when the queue is empty. The grabbed pictures are dropped (memory only)."""
    waiting = 0
    for _ in range(limit):
        start = pc()
        if not camera.grab():
            break
        if pc() - start > 0.012:            # had to wait for a new picture -> nothing was waiting
            break
        waiting += 1
    return waiting


def stats(values):
    if not values:
        return None
    ordered = sorted(values)
    return {"mean": round(statistics.fmean(values), 1), "p50": round(ordered[len(ordered) // 2], 1),
            "p95": round(ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))], 1), "max": round(ordered[-1], 1),
            "n": len(values)}


def browsers():
    found = []
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() in ("chrome.exe", "msedge.exe"):
            found.append(p)
    return found


def sampler(stop):
    cores = psutil.cpu_count() or 1
    watched = browsers()
    for p in [ME] + watched:
        try:
            p.cpu_percent(None)
        except psutil.Error:
            pass
    psutil.cpu_percent(None)
    start = time.monotonic()
    while not stop.wait(5):
        browser_cpu = 0.0
        for p in watched:
            try:
                browser_cpu += p.cpu_percent(None)
            except psutil.Error:
                pass
        samples.append({"t": round(time.monotonic() - start), "cpu_me": round(ME.cpu_percent(None) / cores, 1),
                        "cpu_all": psutil.cpu_percent(None), "ram_mb": round(ME.memory_info().rss / 2**20),
                        "ram_free_mb": round(psutil.virtual_memory().available / 2**20),
                        "browser_cpu": round(browser_cpu / cores, 1), "threads": ME.num_threads()})


def camera_alone(engine_module, seconds):
    """Camera FPS without any AI (same opening as the engine)."""
    camera = engine_module.open_camera(config.CAMERA_SOURCE)
    if not camera.isOpened():
        return {"opened": False}
    opened = pc()
    reads, frames = [], 0
    size = None
    while pc() - opened < seconds:
        start = pc()
        ok, frame = camera.read()
        reads.append((pc() - start) * 1000)
        if ok:
            frames += 1
            size = f"{frame.shape[1]}x{frame.shape[0]}"
    camera.release()
    return {"opened": True, "fps": round(frames / seconds, 1), "read_ms": stats(reads), "resolution": size}


# ---------------- a browser-like client: video stream + /api/live every second ----------------

def make_client():
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    opener.open(f"http://127.0.0.1:{PORT}/_prof_login", timeout=30).read()
    return opener


def watch_stream(opener, stop):
    try:
        stream = opener.open(f"http://127.0.0.1:{PORT}/video_feed", timeout=30)
    except Exception as error:
        print("video stream:", error)
        return
    previous = None
    while not stop.is_set():
        line = stream.readline()
        if not line:
            break
        if line.startswith(b"--frame"):
            now = pc()
            display["frames"] += 1
            display["first"] = display["first"] or now
            display["last"] = now
            if previous:
                display["gaps"].append((now - previous) * 1000)
            previous = now
        else:
            display["bytes"] += len(line)


def poll_api(opener, stop):
    while not stop.wait(1):
        start = pc()
        try:
            request = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/live", headers={"X-Requested-With": "fetch"})
            opener.open(request, timeout=30).read()
            api_times.append((pc() - start) * 1000)
        except Exception as error:
            api_times.append(None)
            print("api/live:", error)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--minutes", type=float, default=10)
    parser.add_argument("--label", default="before")
    parser.add_argument("--set", action="append", default=[], metavar="NAME=VALUE",
                        help="change one config switch for this run only, e.g. --set CAPTURE_THREAD=False")
    args = parser.parse_args()
    for item in args.set:                                   # only in this run's memory - config.py is not changed
        name, value = item.split("=", 1)
        setattr(config, name, eval(value, {}))
        print(f"   (this run: config.{name} = {value})")

    # A copy of the database: the real one is never changed
    folder = tempfile.mkdtemp(prefix="sc_prof_")
    copy = os.path.join(folder, "copy.db")
    shutil.copy(config.REAL_DATABASE_PATH, copy)
    from web.capture_store import strip_photos
    strip_photos(copy)
    config.DATABASE_PATH = config.REAL_DATABASE_PATH = copy

    import core.engine as E
    print("1/3 camera alone (15 s)...")
    camera_only = camera_alone(E, 15)
    print("   ", camera_only)

    print("2/3 loading the AI model + face detector...")
    ram_before = ME.memory_info().rss / 2**20
    start = pc()
    real_open = E.open_camera
    E.open_camera = lambda source: TimedCamera(real_open(source))
    engine = E.CameraEngine(config.CAMERA_SOURCE)
    load_s = pc() - start
    ram_loaded = ME.memory_info().rss / 2**20

    import app as dashboard
    from flask import redirect, session
    from database import db
    from web.history import SessionSaver
    db.init_db()
    dashboard.apply_settings_to_engine(engine, db.get_settings())
    dashboard.app.config["ENGINE"] = dashboard.app.config["CAMERA_ENGINE"] = engine
    teacher = next(u for u in db.list_users() if u["role"] == "Teacher")

    @dashboard.app.route("/_prof_login")
    def _prof_login():
        session.clear()
        session["user_id"], session["last_seen"] = teacher["id"], time.time()
        return "ok"

    @dashboard.app.route("/_prof")
    def _prof():
        _prof_login()
        return redirect("/live")

    # time each part of the loop
    engine.detector.detect = timed("detect (YuNet, incl. tiles)", engine.detector.detect)
    engine.detector._detect_tiles = timed("tiles (part of detect)", engine.detector._detect_tiles)
    engine.tracker.update = timed("tracker", engine.tracker.update)
    real_predict = engine.classifier.predict

    def predict(*a, **k):
        cnn_moments.append(time.monotonic())
        return real_predict(*a, **k)
    engine.classifier.predict = timed(f"CNN ({config.LIVE_MODEL_SET})", predict)
    E.face_quality = timed("quality gate", E.face_quality)
    E.draw_student = timed("drawing", E.draw_student)
    E.encode_jpeg = timed("JPEG", E.encode_jpeg)
    engine.listener = timed("database (inside publish)", SessionSaver())
    real_publish = engine._publish
    faces_seen = []

    def publish(students, jpeg, fps, latency_ms, resolution):
        before = pc()
        real_publish(students, jpeg, fps, latency_ms, resolution)
        current["publish (stats, alerts, database)"] += (pc() - before) * 1000
        now = pc()
        camera = getattr(engine, "_camera", None)
        if hasattr(camera, "frame_age"):              # Step 2 reader: age since the picture came from the camera
            per_frame["frame age at publish"].append(camera.frame_age * 1000)
            dropped[0] = camera.dropped
        else:
            per_frame["frame age at publish"].append((now - last_read_end[0]) * 1000)
        loop_end = publish.last
        if loop_end:
            per_frame["whole loop"].append((now - loop_end) * 1000)
        publish.last = now
        faces_seen.append(len(students))
        for name, value in current.items():
            per_frame[name].append(value)
        current.clear()
    publish.last = None
    engine._publish = publish

    import logging
    from werkzeug.serving import make_server
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    server = make_server("127.0.0.1", PORT, dashboard.app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    print(f"3/3 live for {args.minutes} min (optional: open http://127.0.0.1:{PORT}/_prof in Chrome)...")
    stop = threading.Event()
    threading.Thread(target=sampler, args=(stop,), daemon=True).start()
    start_click = pc()
    engine.start_session()
    while not per_frame["whole loop"] and pc() - start_click < 60:
        time.sleep(0.05)
    first_frame_s = pc() - start_click
    opener = make_client()
    threading.Thread(target=watch_stream, args=(opener, stop), daemon=True).start()
    threading.Thread(target=poll_api, args=(opener, stop), daemon=True).start()
    run_start = pc()
    end = time.monotonic() + args.minutes * 60
    while time.monotonic() < end:
        time.sleep(15)
        done = (pc() - run_start) / 60
        fps = 1000 / statistics.fmean(per_frame["whole loop"][-30:]) if per_frame["whole loop"] else 0
        last = samples[-1] if samples else {}
        print(f"   {done:4.1f} min  loop {fps:4.1f} fps  faces {faces_seen[-1] if faces_seen else 0}  "
              f"CPU {last.get('cpu_all', '?')}%  RAM {last.get('ram_mb', '?')} MB")
    run_s = pc() - run_start
    stop_click = pc()
    engine.stop_session()
    stop_s = pc() - stop_click
    stop.set()
    server.shutdown()

    # ---------------- results ----------------
    loop = per_frame["whole loop"]
    loop_fps = 1000 / statistics.fmean(loop) if loop else 0
    cnn_gaps = [(b - a) * 1000 for a, b in zip(cnn_moments, cnn_moments[1:])]
    camera_fps = camera_only.get("fps") or 0
    waiting = statistics.fmean(backlog) if backlog else 0
    age = stats(per_frame["frame age at publish"])
    # delay camera -> screen = the newest picture is on average half a camera frame old when read + processing
    # (frame age) + stream poll (on average 15 ms) + browser (~20 ms)
    delay_ms = (500 / camera_fps if camera_fps else 0) + (age["mean"] if age else 0) + 15 + 20
    rams = [s["ram_mb"] for s in samples]
    ram_slope = ((rams[-1] - rams[len(rams) // 4]) / (run_s * 0.75 / 60)) if len(rams) > 8 else None
    span = (display["last"] - display["first"]) if display["first"] and display["last"] else 0
    result = {
        "label": args.label, "date": time.strftime("%Y-%m-%d %H:%M"), "minutes": round(run_s / 60, 1),
        "settings_changed": args.set, "camera_reader_dropped": dropped[0],
        "camera": config.CAMERA_SOURCE, "resolution_asked": f"{config.FRAME_WIDTH}x{config.FRAME_HEIGHT}",
        "camera_alone": camera_only, "model_load_s": round(load_s, 1),
        "start_to_first_frame_s": round(first_frame_s, 1), "stop_s": round(stop_s, 2),
        "faces": stats(faces_seen),
        "loop_fps": round(loop_fps, 1), "cnn_runs_per_s": round(len(cnn_moments) / run_s, 2),
        "cnn_gap_ms": stats(cnn_gaps),
        "display_fps": round(display["frames"] / span, 1) if span else None,
        "display_gap_ms": stats(display["gaps"]), "stream_kb_per_frame": round(display["bytes"] / max(display["frames"], 1) / 1024, 1),
        "estimated_delay_ms": round(delay_ms), "thread_errors": thread_errors,
        "last_frame_at_min": round((publish.last - run_start) / 60, 1) if publish.last else None,
        "parts_ms": {name: stats(values) for name, values in per_frame.items()},
        "api_live_ms": stats([t for t in api_times if t is not None]), "api_live_failed": api_times.count(None),
        "cpu_all": stats([s["cpu_all"] for s in samples]), "cpu_this_program": stats([s["cpu_me"] for s in samples]),
        "browser_cpu": stats([s["browser_cpu"] for s in samples]),
        "ram_mb": {"before_model": round(ram_before), "after_model": round(ram_loaded),
                   "during": stats(rams), "growth_mb_per_min": round(ram_slope, 1) if ram_slope is not None else None},
        "ram_free_min_mb": min((s["ram_free_mb"] for s in samples), default=None),
        "threads": max((s["threads"] for s in samples), default=None),
        "smoothing": {"mode": config.SMOOTHING, "ema_seconds": getattr(config, "EMA_SECONDS", None),
                      "cnn_every_n_frames": config.PREDICT_EVERY_N_FRAMES},
        "samples": samples,
    }
    os.makedirs(OUT_FOLDER, exist_ok=True)
    path = os.path.join(OUT_FOLDER, f"live_{args.label}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1)
    shutil.rmtree(folder, ignore_errors=True)

    print("\n================ RESULTS ================")
    for key in ("camera_alone", "model_load_s", "start_to_first_frame_s", "stop_s", "faces", "loop_fps",
                "cnn_runs_per_s", "display_fps", "estimated_delay_ms", "last_frame_at_min", "thread_errors",
                "api_live_ms", "cpu_all", "cpu_this_program", "browser_cpu", "ram_mb", "threads"):
        print(f"{key:32} {result[key]}")
    print("time per part (ms per frame):")
    for name, value in result["parts_ms"].items():
        print(f"   {name:36} {value}")
    print("saved", path)


if __name__ == "__main__":
    main()
