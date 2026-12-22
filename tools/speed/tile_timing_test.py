# ============================================================
# SMART CLASSROOM - Camera upgrade 1: small faces without losing speed (no camera needed)
#
# The REAL engine (detection, tracking, CNN v3 + v4b, Step H, drawing, JPEG) on a SIMULATED 1280 x 720 classroom:
# 25 FER2013 test faces in 5 rows, front row 60 px ... back row 22 px (tools/camera/synthetic_classroom.py, memory only).
# Variants:
#   no tiles                       (TILED_DETECTION = False, as now)
#   tiles every frame              (TILE_EVERY_N_SECONDS = 0)
#   tiles every 2 s, same thread   (the video waits for the tile pass)
#   tiles every 2 s, background    (TILE_IN_BACKGROUND = True: a second thread, the video goes on)
# Measured over 15 s: FPS, latency, students found (of 25) and found per row (face size).
#
#   python tools\speed\tile_timing_test.py          (about 2 minutes)
# Output: results\tile_timing.json
# ============================================================

import json
import os
import sys
import time
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from core import engine as engine_module
from models.detector import overlap
from core.engine import CameraEngine
from tools.speed.benchmark_fps import PictureCamera
from tools.camera.synthetic_classroom import ROW_SIZES, graded_classroom

OUTPUT = os.path.join("results", "tile_timing.json")
VARIANTS = [
    ("no tiles", {"TILED_DETECTION": False}),
    ("tiles every frame", {"TILED_DETECTION": True, "TILE_EVERY_N_SECONDS": 0}),
    ("tiles every 2 s (same thread)", {"TILED_DETECTION": True, "TILE_EVERY_N_SECONDS": 2.0, "TILE_IN_BACKGROUND": False}),
    ("tiles every 2 s (background)", {"TILED_DETECTION": True, "TILE_EVERY_N_SECONDS": 2.0, "TILE_IN_BACKGROUND": True}),
    ("tiles every 3 s (same thread)", {"TILED_DETECTION": True, "TILE_EVERY_N_SECONDS": 3.0, "TILE_IN_BACKGROUND": False}),
    ("tiles every 4 s (same thread)", {"TILED_DETECTION": True, "TILE_EVERY_N_SECONDS": 4.0, "TILE_IN_BACKGROUND": False}),
    ("top tiles every 2 s (same thread)", {"TILED_DETECTION": True, "TILE_EVERY_N_SECONDS": 2.0, "TILE_IN_BACKGROUND": False,
                                           "TILE_TOP_ONLY": True}),
    ("top tiles every 2 s (background)", {"TILED_DETECTION": True, "TILE_EVERY_N_SECONDS": 2.0, "TILE_IN_BACKGROUND": True,
                                          "TILE_TOP_ONLY": True}),
]


def found(engine, boxes):
    """Which of the true students the engine is tracking right now (a track box on the true face)."""
    tracks = [t.box for t in list(engine.tracker.tracks)]
    return [any(overlap(truth, box) > 0.3 for box in tracks) for truth in boxes]


def measure(picture, boxes, sizes, settings, seconds=15, extra=None):
    with mock.patch.multiple(config, **settings, **(extra or {})):
        engine_module.open_camera = lambda source: PictureCamera(picture)
        engine = CameraEngine()
        engine.start_session()
        time.sleep(4)                                            # warm-up (and the first tile pass)
        fps, latency, hits = [], [], []
        for _ in range(seconds):
            time.sleep(1)
            snap = engine.snapshot()
            fps.append(snap["camera"]["fps"])
            latency.append(snap["latency_ms"])
            hits.append(found(engine, boxes))
        engine.stop_session()
    hits = np.array(hits)
    per_row = {f"{size} px": round(100 * float(hits[:, [i for i, s in enumerate(sizes) if s == size]].mean()), 1)
               for size in ROW_SIZES}
    return {"fps": round(float(np.mean(fps)), 1), "fps_min": round(float(np.min(fps)), 1),
            "latency_ms": round(float(np.mean(latency)), 1),
            "students_found": round(float(hits.sum(axis=1).mean()), 1), "of": len(boxes), "found_per_row_pct": per_row}


ROUND_2 = [                               # the closest ones, measured twice more (FPS changes ~0.3 between runs)
    ("no tiles", {"TILED_DETECTION": False}),
    ("tiles every 3 s (same thread)", {"TILED_DETECTION": True, "TILE_EVERY_N_SECONDS": 3.0, "TILE_IN_BACKGROUND": False}),
    ("tiles every 4 s (background)", {"TILED_DETECTION": True, "TILE_EVERY_N_SECONDS": 4.0, "TILE_IN_BACKGROUND": True}),
    ("top tiles every 3 s (same thread)", {"TILED_DETECTION": True, "TILE_EVERY_N_SECONDS": 3.0, "TILE_IN_BACKGROUND": False,
                                           "TILE_TOP_ONLY": True}),
    ("tiles x1.5 every 2 s (same thread)", {"TILED_DETECTION": True, "TILE_EVERY_N_SECONDS": 2.0, "TILE_IN_BACKGROUND": False,
                                            "TILE_UPSCALE": 1.5}),
]


# python tools\speed\tile_timing_test.py --final : the decision run - each variant twice, nothing else running
FINAL = [VARIANTS[0], VARIANTS[1], VARIANTS[2], ROUND_2[2], ROUND_2[3], ROUND_2[4]]


def all_on():
    """python tools\\speed\\tile_timing_test.py --all-on : the speed with EVERY camera upgrade as set in config.py
    (tiles, stronger tracking, CLAHE), twice, on the simulated classroom AND the standard 25-face benchmark picture
    (tools/speed/benchmark_fps.py). Saved to results\\camera_upgrade_speed.json."""
    from tools.speed.benchmark_fps import classroom_picture
    picture, boxes, sizes = graded_classroom(seed=0)
    standard = classroom_picture(25)
    switches = {"TILED_DETECTION": config.TILED_DETECTION, "TILE_EVERY_N_SECONDS": config.TILE_EVERY_N_SECONDS,
                "TILE_TOP_ONLY": config.TILE_TOP_ONLY, "STRONG_TRACKING": config.STRONG_TRACKING,
                "CLAHE_MODE": config.CLAHE_MODE}
    report = {"switches": switches, "rows": []}
    for name, pic, truth, s in (("simulated classroom (60-22 px)", picture, boxes, sizes),
                                ("benchmark picture (25 faces)", standard, [], [])):
        for version, settings in (("as before", {"TILED_DETECTION": False, "STRONG_TRACKING": False, "CLAHE_MODE": "off"}),
                                  ("all upgrades on", dict(switches))):
            runs = [measure(pic, truth or [(0, 0, 1, 1)], s or ROW_SIZES[:1], settings) for _ in range(2)]
            row = {"picture": name, "version": version, "fps": round(float(np.mean([r["fps"] for r in runs])), 1),
                   "fps_min": min(r["fps_min"] for r in runs),
                   "latency_ms": round(float(np.mean([r["latency_ms"] for r in runs])), 1),
                   "students_found": runs[0]["students_found"] if truth else None}
            report["rows"].append(row)
            print(row, flush=True)
    with open(os.path.join("results", "camera_upgrade_speed.json"), "w") as f:
        json.dump(report, f, indent=2)


def main(extra=None, output=OUTPUT):
    if "--all-on" in sys.argv:
        return all_on()
    picture, boxes, sizes = graded_classroom(seed=0)
    report = {"picture": "1280x720 simulated classroom, 25 FER2013 test faces, rows " + " / ".join(f"{s} px" for s in ROW_SIZES),
              "settings": extra or {}, "variants": [], "round_2": []}
    for name, settings in ([] if "--final" in sys.argv else VARIANTS):
        row = {"variant": name, **measure(picture, boxes, sizes, settings, extra=extra)}
        report["variants"].append(row)
        print(row, flush=True)
    for name, settings in (FINAL if "--final" in sys.argv else ROUND_2):
        runs = [measure(picture, boxes, sizes, settings, extra=extra) for _ in range(2)]
        row = {"variant": name, "fps": round(float(np.mean([r["fps"] for r in runs])), 1),
               "fps_min": min(r["fps_min"] for r in runs), "students_found": runs[0]["students_found"],
               "of": len(boxes), "found_per_row_pct": runs[0]["found_per_row_pct"]}
        report["round_2"].append(row)
        print("round 2", row, flush=True)
    with open(output, "w") as f:
        json.dump(report, f, indent=2)
    print(f"Saved {output}")


if __name__ == "__main__":
    main()
