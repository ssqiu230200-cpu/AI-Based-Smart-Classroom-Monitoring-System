# ============================================================
# SMART CLASSROOM - camera speed WITHOUT a camera and without anybody in front of it (v1.3.1, part A2)
#
# The REAL engine (YuNet + my CNNs + tracker + drawing + JPEG + database on a COPY) runs on a SIMULATED camera:
# FER2013 test faces (public data) pasted on a 1280 x 720 picture (tools/camera/synthetic_classroom.py), delivered at
# 30 pictures per second like the W6 webcam. Every step is timed:
#   camera read, face detection, tracker, emotion model (CNN), drawing, JPEG, publish (stats/alerts/database),
#   sending to the browser (publish -> the viewer received the picture), small LAN picture.
# Then viewers are added (this laptop's Live Monitor, phones / other computers on the Wi-Fi, a Head of Department
# view) and the tool checks that they do NOT cause extra face detection or CNN runs (viewers only get results
# the laptop already computed) and how much they slow the camera loop.
#
# Privacy: every picture exists only in memory; nothing is saved (no picture, no video). The database is a copy.
#   python tools\speed\speed_no_camera.py --seconds 40 --label after
# Results: results\speed\nocam_<label>.json  (+ a table printed at the end)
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

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT)
sys.path.insert(0, os.path.join(PROJECT, "tools", "camera"))           # synthetic_classroom.py (v1.4.4)
os.chdir(PROJECT)

import cv2                                                          # noqa: E402
import numpy as np                                                  # noqa: E402
import psutil                                                       # noqa: E402

import config                                                       # noqa: E402
import synthetic_classroom as sim                                   # noqa: E402

PORT = 5096
FAKE_LAN_HEADER = "X-Speed-Test-Lan"       # this tool only: the request is treated as coming from a phone on Wi-Fi
OUT_FOLDER = os.path.join(PROJECT, "results", "speed")
pc = time.perf_counter
ME = psutil.Process()

parts = defaultdict(list)          # step -> ms per picture (current scenario)
current = defaultdict(float)
calls = defaultdict(int)           # step -> number of calls (current scenario)
last_publish = [None]              # perf_counter when the engine published its newest picture
last_read_end = [0.0]              # perf_counter when the camera gave the picture now being processed
received = defaultdict(list)       # viewer kind -> ms from publish to the viewer receiving the picture
lock = threading.Lock()


def stats(values):
    values = [v for v in values if v is not None]
    if not values:
        return None
    ordered = sorted(values)
    return {"mean": round(statistics.fmean(values), 1), "p50": round(ordered[len(ordered) // 2], 1),
            "p95": round(ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))], 1), "n": len(values)}


def timed(name, function):
    def wrapper(*args, **kwargs):
        start = pc()
        try:
            return function(*args, **kwargs)
        finally:
            current[name] += (pc() - start) * 1000
            calls[name] += 1
    return wrapper


# ---------------- the simulated camera ----------------

def one_face_frames(count=24):
    """One student, face about 150 px wide in the middle (like sitting in front of the laptop), small movement."""
    face = sim.test_faces(1, seed=3)[0]
    frames = []
    for i in range(count):
        picture = np.full((sim.HEIGHT, sim.WIDTH), sim.BACKGROUND, np.uint8)
        sim.paste(picture, face, 560 + (i % 6) - 3, 240 + (i % 4) - 2, 150)
        frames.append(cv2.cvtColor(picture, cv2.COLOR_GRAY2BGR))
    return frames


def class_frames(count=24):
    """25 students in 5 rows (front 60 px ... back 22 px, as a 1280 x 720 camera sees a normal room)."""
    base, _, _ = sim.graded_classroom(seed=0)
    return [np.roll(base, ((i % 5) - 2, (i % 3) - 1), axis=(0, 1)).copy() for i in range(count)]


class FakeCamera:
    """Behaves like cv2.VideoCapture of the W6 webcam: 1280 x 720 pictures at 30 per second (memory only)."""
    FPS = 30.0

    def __init__(self):
        self.frames = SCENE["frames"]
        self.i = 0
        self.next_time = pc()
        self.opened = True

    def read(self):
        wait = self.next_time - pc()
        if wait > 0:
            time.sleep(wait)
        self.next_time = max(self.next_time + 1 / self.FPS, pc() - 0.1)
        start = pc()
        frame = SCENE["frames"][self.i % len(SCENE["frames"])].copy()   # a new picture buffer, like a camera
        self.i += 1
        current["camera read (copy)"] += (pc() - start) * 1000
        last_read_end[0] = pc()
        return True, frame

    def grab(self):
        return True

    def isOpened(self):
        return self.opened

    def get(self, prop):
        return {cv2.CAP_PROP_FPS: self.FPS, cv2.CAP_PROP_FRAME_WIDTH: 1280, cv2.CAP_PROP_FRAME_HEIGHT: 720}.get(prop, 0)

    def set(self, prop, value):
        return False

    def release(self):
        self.opened = False


SCENE = {"frames": None}


# ---------------- viewers ----------------

def lan_middleware(wsgi_app):
    """Test only: a request with FAKE_LAN_HEADER looks like it comes from a phone on the Wi-Fi (192.168.1.77),
    so the server sends it the smaller LAN picture exactly as for a real phone."""
    def middleware(environ, start_response):
        if environ.get("HTTP_" + FAKE_LAN_HEADER.upper().replace("-", "_")):
            environ["REMOTE_ADDR"] = "192.168.1.77"
        return wsgi_app(environ, start_response)
    return middleware


def client(role, lan=False):
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    if lan:
        opener.addheaders = [(FAKE_LAN_HEADER, "1")]
    opener.open(f"http://127.0.0.1:{PORT}/_speed_login?role={role}", timeout=30).read()
    return opener


def watch_stream(opener, kind, stop):
    """Reads /video_feed like a browser; notes the time between two pictures (display fps = 1000 / gap)."""
    try:
        stream = opener.open(f"http://127.0.0.1:{PORT}/video_feed", timeout=30)
    except Exception as error:
        print("video stream:", error)
        return
    previous = None
    while not stop.is_set():
        line = stream.readline()
        if not line:
            return
        if line.startswith(b"--frame"):
            now = pc()
            if previous is not None:
                received[kind + " (gap between pictures)"].append((now - previous) * 1000)
            previous = now


def poll(opener, path, kind, stop):
    while not stop.wait(1):
        start = pc()
        try:
            request = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", headers={"X-Requested-With": "fetch"})
            opener.open(request, timeout=30).read()
            received[kind].append((pc() - start) * 1000)
        except Exception as error:
            received[kind].append(None)
            print(path, error)


# ---------------- one scenario ----------------

def run_scenario(name, frames, viewers, seconds, engine_box):
    SCENE["frames"] = frames
    stop = threading.Event()
    threads = []
    for kind, role, lan, path in viewers:
        opener = client(role, lan)
        target = (watch_stream, (opener, kind, stop)) if path == "/video_feed" else (poll, (opener, path, kind, stop))
        thread = threading.Thread(target=target[0], args=target[1], daemon=True)
        thread.start()
        threads.append(thread)
    time.sleep(8)                                               # warm up: tracker, viewers connected
    parts.clear(); calls.clear(); received.clear()
    ME.cpu_percent(None); psutil.cpu_percent(None)
    start = pc()
    time.sleep(seconds)
    span = pc() - start
    cores = psutil.cpu_count() or 1
    cpu_me, cpu_all = ME.cpu_percent(None) / cores, psutil.cpu_percent(None)
    engine = engine_box[0]
    loop = parts.get("whole loop", [])
    pictures = len(loop)
    result = {
        "scenario": name, "seconds": round(span), "viewers": [v[0] for v in viewers],
        "faces": stats(engine_box[1][-pictures:]) if pictures else None,
        "loop_fps": round(1000 / statistics.fmean(loop), 1) if loop else 0,
        "pictures": pictures,
        "detections_per_picture": round(calls["face detection (YuNet)"] / max(pictures, 1), 2),
        "cnn_runs_per_s": round(calls["emotion model (CNN)"] / span, 2),
        "frame_age_ms": stats(parts.get("camera -> result (frame age)", [])),
        "camera_dropped": getattr(getattr(engine, "_camera", None), "dropped", None),
        "cpu_this_program_pct": round(cpu_me, 1), "cpu_laptop_pct": cpu_all,
        "ram_mb": round(ME.memory_info().rss / 2**20),
        "steps_ms": {k: stats(v) for k, v in parts.items()},
        "viewers_ms": {k: stats(v) for k, v in received.items()},
        "viewer_failures": sum(v.count(None) for v in received.values()),
    }
    stop.set()
    for thread in threads:
        thread.join(timeout=3)
    time.sleep(1.5)                                             # streams notice the closed connection
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=float, default=40)
    parser.add_argument("--label", default="now")
    parser.add_argument("--only", default="", help="comma list of scenario numbers to run (default: all)")
    parser.add_argument("--set", action="append", default=[], metavar="NAME=VALUE",
                        help="change one config switch for this run only, e.g. --set TILE_IN_BACKGROUND=True")
    args = parser.parse_args()
    for item in args.set:                                   # only in this run's memory - config.py is not changed
        name, value = item.split("=", 1)
        setattr(config, name, eval(value, {}))
        print(f"   (this run: config.{name} = {value})")
    ME.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)

    folder = tempfile.mkdtemp(prefix="sc_nocam_")
    copy = os.path.join(folder, "copy.db")
    shutil.copy(config.REAL_DATABASE_PATH, copy)
    from web.capture_store import strip_photos
    strip_photos(copy)
    config.DATABASE_PATH = config.REAL_DATABASE_PATH = copy
    config.CAMERA_SOURCE = 0

    import core.engine as E
    E.open_camera = lambda source: FakeCamera()
    print("loading the AI model + face detector...")
    engine = E.CameraEngine(0)

    import app as dashboard
    from flask import request, session
    from database import db
    from web.history import SessionSaver
    db.init_db()
    dashboard.apply_settings_to_engine(engine, db.get_settings())
    dashboard.app.config["ENGINE"] = dashboard.app.config["CAMERA_ENGINE"] = engine
    users = db.list_users()
    by_role = {"teacher": next(u for u in users if u["role"] == "Teacher"),
               "admin": next(u for u in users if db.is_admin(u))}

    @dashboard.app.route("/_speed_login")
    def _speed_login():
        session.clear()
        session["user_id"], session["last_seen"] = by_role[request.args["role"]]["id"], time.time()
        return "ok"

    # time every step of the camera loop
    engine.detector.detect = timed("face detection (YuNet)", engine.detector.detect)
    engine.tracker.update = timed("tracker", engine.tracker.update)
    engine.classifier.predict = timed("emotion model (CNN)", engine.classifier.predict)
    E.face_quality = timed("quality gate", E.face_quality)
    E.draw_student = timed("drawing boxes", E.draw_student)
    E.encode_jpeg = timed("JPEG", E.encode_jpeg)
    dashboard.small_jpeg = timed("small LAN picture (once per picture)", dashboard.small_jpeg)
    engine.listener = SessionSaver()            # real database writes (on the copy), as in the dashboard
    real_publish = engine._publish
    faces_seen = []

    def publish(students, jpeg, fps, latency_ms, resolution, **kw):
        before = pc()
        real_publish(students, jpeg, fps, latency_ms, resolution, **kw)
        now = pc()
        current["publish (stats, alerts, database)"] += (now - before) * 1000
        last_publish[0] = now
        parts["camera -> result (frame age)"].append((now - last_read_end[0]) * 1000)
        if publish.last:
            parts["whole loop"].append((now - publish.last) * 1000)
        publish.last = now
        faces_seen.append(len(students))
        for name, value in current.items():
            parts[name].append(value)
        current.clear()
    publish.last = None
    engine._publish = publish

    # "sending to the browser": when the stream generator hands each picture to the server
    real_stream = dashboard.mjpeg_stream

    def stream(engine_, small=False):
        for chunk in real_stream(engine_, small):
            with lock:
                # the generator only sends the newest published picture
                jpeg_time = last_publish[0]
            if jpeg_time is not None:
                parts["publish -> sent to viewer (" + ("LAN" if small else "laptop") + ")"].append(
                    (pc() - jpeg_time) * 1000)
            yield chunk
    dashboard.mjpeg_stream = stream

    dashboard.app.wsgi_app = lan_middleware(dashboard.app.wsgi_app)
    dashboard.serve(dashboard.app, "127.0.0.1", PORT, background=True)
    time.sleep(1)

    one, many = one_face_frames(), class_frames()
    SCENE["frames"] = one
    engine.start_session()
    while not parts["whole loop"]:
        time.sleep(0.1)
    laptop = ("laptop Live Monitor: video", "teacher", False, "/video_feed")
    laptop_api = ("laptop Live Monitor: /api/live", "teacher", False, "/api/live")
    phones = [(f"phone {n}: video (LAN)", "admin", True, "/video_feed") for n in (1, 2, 3)]
    phones_api = [(f"phone {n}: /api/live", "admin", True, "/api/live") for n in (1, 2, 3)]
    hod = ("HoD view: /api/hod/live", "admin", True, f"/api/hod/live")
    scenarios = [
        ("1 face, no viewer", one, []),
        ("1 face, laptop Live Monitor", one, [laptop, laptop_api]),
        ("1 face, laptop + 3 phones + HoD", one, [laptop, laptop_api] + phones + phones_api + [hod]),
        ("25 faces, no viewer", many, []),
        ("25 faces, laptop Live Monitor", many, [laptop, laptop_api]),
        ("25 faces, laptop + 3 phones + HoD", many, [laptop, laptop_api] + phones + phones_api + [hod]),
    ]
    wanted = {int(x) for x in args.only.split(",") if x.strip()}
    results = []
    for number, (name, frames, viewers) in enumerate(scenarios, 1):
        if wanted and number not in wanted:
            continue
        print(f"{number}/{len(scenarios)} {name} ({args.seconds:.0f} s)...", flush=True)
        result = run_scenario(name, frames, viewers, args.seconds, (engine, faces_seen))
        results.append(result)
        print(f"     loop {result['loop_fps']} fps, faces {result['faces'] and result['faces']['p50']}, "
              f"detections/picture {result['detections_per_picture']}, CNN {result['cnn_runs_per_s']}/s, "
              f"CPU laptop {result['cpu_laptop_pct']}%", flush=True)
    engine.stop_session()

    out = {"label": args.label, "date": time.strftime("%Y-%m-%d %H:%M"), "source": "simulated 1280x720 at 30 fps",
           "model_set": config.LIVE_MODEL_SET, "cnn_every_n_frames": config.PREDICT_EVERY_N_FRAMES,
           "cpu_cores": psutil.cpu_count(), "settings_changed": args.set, "scenarios": results}
    os.makedirs(OUT_FOLDER, exist_ok=True)
    path = os.path.join(OUT_FOLDER, f"nocam_{args.label}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    shutil.rmtree(folder, ignore_errors=True)

    print("\n================ RESULTS (ms per picture, mean) ================")
    for r in results:
        print(f"\n{r['scenario']}: {r['loop_fps']} fps, delay camera->result {r['frame_age_ms']}, "
              f"CPU laptop {r['cpu_laptop_pct']}%, this program {r['cpu_this_program_pct']}%")
        for step, value in r["steps_ms"].items():
            print(f"   {step:44} {value and value['mean']}")
        for viewer, value in r["viewers_ms"].items():
            print(f"   viewer {viewer:37} {value}")
    print("saved", path)


if __name__ == "__main__":
    main()
