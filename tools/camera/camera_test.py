# ============================================================
# SMART CLASSROOM - Final upgrade Part 1: camera test (run it when the W6 webcam is connected)
#
#   1. Finds the camera: tries camera numbers 0-4 and lists the ones that give a picture.
#   2. For 1280 x 720 and 1920 x 1080: the size the camera really gives, its FPS, and - with YuNet on the whole
#      picture and with tiles (TILED_DETECTION) - how many faces are found, how big they are (pixels) and how long
#      the detection takes.
#   3. Camera upgrade: the Camera Setup Assistant numbers (faces, sizes, lighting, blur, FPS, advice) and the REAL
#      engine "as before" vs "upgrade" (top tiles every few seconds, stronger tracking, camera lock): FPS, students
#      counted, anonymous IDs made, and which camera settings the W6 lets us lock - at both resolutions.
#   4. Saves the numbers in results\camera_test.md. NO picture is saved - every frame is dropped after counting.
#
# How to run (sit / let the students sit where they normally are, light as in a lesson):
#   venv\Scripts\activate
#   python tools\camera\camera_test.py                 (finds the camera by itself, about 1 minute)
#   python tools\camera\camera_test.py --index 1       (if the W6 is not camera 0)
# Close the dashboard first (only one program can use the camera).
# ============================================================

import argparse
import os
import sys
import time
from datetime import datetime

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from models.detector import FaceDetector

RESOLUTIONS = [(1280, 720), (1920, 1080)]
SECONDS = 10                    # per resolution
DETECTION_FRAMES = 8            # frames used for the face counts (with and without tiles)
OUTPUT = os.path.join("results", "camera_test.md")


def open_camera(index, size=None):
    camera = cv2.VideoCapture(index, cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY)
    if size:
        camera.set(cv2.CAP_PROP_FRAME_WIDTH, size[0])
        camera.set(cv2.CAP_PROP_FRAME_HEIGHT, size[1])
    return camera


def find_cameras():
    """Camera numbers 0-4 that deliver a picture (the picture is only checked, then dropped)."""
    working = []
    for index in range(5):
        camera = open_camera(index)
        ok, frame = camera.read() if camera.isOpened() else (False, None)
        if ok and frame is not None:
            working.append((index, f"{frame.shape[1]}x{frame.shape[0]}"))
        camera.release()
    return working


def measure(index, size, detector):
    camera = open_camera(index, size)
    if not camera.isOpened():
        return None
    frames, start, real = 0, time.time(), None
    while time.time() - start < SECONDS:                       # 1. how fast the camera delivers pictures
        ok, frame = camera.read()
        if ok:
            frames += 1
            real = f"{frame.shape[1]}x{frame.shape[0]}"
    fps = frames / SECONDS
    result = {"asked": f"{size[0]}x{size[1]}", "got": real, "camera_fps": round(fps, 1)}
    saved = (config.TILED_DETECTION, config.TILE_EVERY_N_SECONDS)
    config.TILE_EVERY_N_SECONDS = 0                            # this part: tiles on EVERY frame (the old test)
    for tiled in (False, True):                                # 2. faces found, their size, detection time
        config.TILED_DETECTION = tiled
        counts, sizes, times = [], [], []
        for _ in range(DETECTION_FRAMES):
            ok, frame = camera.read()
            if not ok:
                continue
            t = time.perf_counter()
            faces = detector.detect(frame)
            times.append((time.perf_counter() - t) * 1000)
            counts.append(len(faces))
            sizes += [min(f[2], f[3]) for f in faces]
            frame = None                                       # the picture is dropped at once
        result["tiles" if tiled else "whole"] = {
            "faces": round(float(np.mean(counts)), 1) if counts else 0,
            "size_min": int(min(sizes)) if sizes else None, "size_median": int(np.median(sizes)) if sizes else None,
            "under_36": int(sum(s < config.MIN_FACE_SIZE_EMOTION for s in sizes) / max(len(counts), 1)),
            "detect_ms": round(float(np.mean(times))) if times else None}
    config.TILED_DETECTION, config.TILE_EVERY_N_SECONDS = saved
    # 3. Camera Setup Assistant at this resolution (numbers + advice, core/camera_check.py)
    from core.camera_check import run_check
    result["setup"] = run_check(camera, FaceDetector("yunet"), seconds=3)
    camera.release()
    # 4. The REAL engine at this resolution: as before vs with the camera upgrade (tiles every N s, stronger
    #    tracking, camera lock) - FPS, students counted and IDs made (fewer = steadier IDs)
    for name, switches in UPGRADE_VARIANTS:
        result[name] = engine_run(index, size, switches)
    return result


UPGRADE_VARIANTS = [
    ("as_before", {"TILED_DETECTION": False, "STRONG_TRACKING": False, "LOCK_CAMERA_SETTINGS": False}),
    ("upgrade", {"TILED_DETECTION": True, "STRONG_TRACKING": True, "LOCK_CAMERA_SETTINGS": True}),
]
ENGINE_SECONDS = 15


def engine_run(index, size, switches):
    """The dashboard's own engine for ENGINE_SECONDS on the camera (pictures in memory only)."""
    from unittest import mock
    from core.engine import CameraEngine
    with mock.patch.multiple(config, FRAME_WIDTH=size[0], FRAME_HEIGHT=size[1], **switches):
        engine = CameraEngine(source=index)
        engine.start_session()
        time.sleep(4)
        fps, students = [], []
        for _ in range(ENGINE_SECONDS):
            time.sleep(1)
            snap = engine.snapshot()
            fps.append(snap["camera"]["fps"])
            students.append(snap["stats"]["total"])
        ids = engine.tracker.next_number - 1
        locked = getattr(engine, "camera_locked", None)
        engine.stop_session()
        time.sleep(1)
    return {"fps": round(float(np.mean(fps)), 1), "fps_min": round(float(np.min(fps)), 1),
            "students": round(float(np.mean(students)), 1), "ids_made": ids, "camera_locked": locked}


def write(index, cameras, results):
    lines = ["# Camera test (final upgrade, Part 1)", "",
             f"Run on {datetime.now():%d %b %Y %H:%M} with `tools/camera/camera_test.py`. Numbers only - no picture was saved.", "",
             "Cameras found: " + (", ".join(f"camera {i} ({size})" for i, size in cameras) or "none"), "",
             f"Tested: camera {index}.", "",
             "| Asked | Camera gave | Camera FPS | Faces found (whole) | Faces found (tiles) | Smallest / median face (whole) | "
             "Faces under 36 px (whole) | Detection ms (whole / tiles) |",
             "|---|---|---|---|---|---|---|---|"]
    for r in results:
        if r is None:
            continue
        w, t = r["whole"], r["tiles"]
        lines.append(f"| {r['asked']} | {r['got']} | {r['camera_fps']} | {w['faces']} | {t['faces']} | "
                     f"{w['size_min']} / {w['size_median']} px | {w['under_36']} | {w['detect_ms']} / {t['detect_ms']} |")
    lines += ["", "## Camera Setup Assistant (3 s, numbers only)", "",
              "| Resolution | Faces | Near / far / too small | Lighting (face / background) | Blurry | FPS | Advice |",
              "|---|---|---|---|---|---|---|"]
    for r in results:
        if r is None:
            continue
        s = r["setup"]
        lines.append(f"| {r['got']} | {s['faces']} | {s['near']} / {s['far']} / {s['too_small']} | {s['lighting']} "
                     f"({s['face_brightness']} / {s['background_brightness']}) | {s['blurry_pct']}% | {s['fps']} | "
                     f"{', '.join(s['advice'])} |")
    lines += ["", f"## The real engine, {ENGINE_SECONDS} s: as before vs camera upgrade", "",
              "as before = no tiles, old tracking, no camera lock. upgrade = top tiles every "
              f"{config.TILE_EVERY_N_SECONDS:g} s, stronger tracking, camera lock (exposure / white balance / focus). "
              "IDs made: fewer = steadier anonymous IDs for the same students. Goal: at least 6 FPS.", "",
              "| Resolution | Version | FPS (lowest) | Students counted | IDs made | Camera lock accepted |",
              "|---|---|---|---|---|---|"]
    for r in results:
        if r is None:
            continue
        for name, _ in UPGRADE_VARIANTS:
            e = r[name]
            lock = ", ".join(k for k, v in (e["camera_locked"] or {}).items() if v) or "–"
            lines.append(f"| {r['got']} | {name.replace('_', ' ')} | {e['fps']} ({e['fps_min']}) | {e['students']} | "
                         f"{e['ids_made']} | {lock} |")
    lines += ["", "How to read it: more faces found and bigger faces at 1920 x 1080 mean that the higher resolution helps",
              "far students. If 1920 x 1080 finds about as many faces as 1280 x 720 + tiles, use the higher resolution",
              "(cheaper than tiles): set CAMERA_RESOLUTION = (1920, 1080) in config.py."]
    with open(OUTPUT, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser(description="Camera test: 1280x720 vs 1920x1080, faces with / without tiles.")
    parser.add_argument("--index", type=int, help="camera number (default: the first one that works)")
    args = parser.parse_args()
    cameras = find_cameras()
    print("Cameras found:", cameras or "none")
    if not cameras and args.index is None:
        print("No camera found. Connect the webcam, close the dashboard and other camera apps, and try again.")
        return
    index = args.index if args.index is not None else cameras[0][0]
    detector = FaceDetector("yunet")
    results = []
    for size in RESOLUTIONS:
        print(f"Measuring camera {index} at {size[0]}x{size[1]} (about {SECONDS + 15 + 2 * (ENGINE_SECONDS + 6)} s)...")
        results.append(measure(index, size, detector))
        print(results[-1])
    write(index, cameras, results)
    print(f"Saved {OUTPUT}")


if __name__ == "__main__":
    main()
