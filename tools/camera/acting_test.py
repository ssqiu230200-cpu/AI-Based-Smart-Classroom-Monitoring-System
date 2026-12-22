# ============================================================
# SMART CLASSROOM - Model upgrade: 5-minute ACTING TEST with the W6 camera (the student does it alone)
#
# The student acts each of the 7 emotions in front of the camera. For every camera frame, ALL final candidate
# models read the biggest face at the same moment, and the window shows their answers side by side.
# Order: angry, disgust, fear, happy, neutral, sad, surprise - each: 6 s "get ready", then 25 s counted.
# Keys: S = skip this emotion, Q = stop early (what was counted is still saved).
# The window also shows the face BRIGHTNESS (0-255) and SIZE (px) with a "TOO DARK" / "TOO FAR" warning, and the
# results save them per emotion (numbers only), so a bad-light run can be recognised.
#
# PRIVACY: the camera picture is only shown on the screen, in memory. NO image, video or face is saved.
#   Only COUNTS and light / size NUMBERS are saved: for each candidate, how often each emotion was read while
#   emotion X was acted, and the mean face brightness / size.
# The candidates (models, weights, bias, temperatures) come from results\model_v4c\final_candidates.json
#   (tools\models\final_candidates.py --part accuracy must have run first).
#
#   Close the dashboard and the Windows Camera app first, then:
#   venv\Scripts\activate
#   python tools\camera\acting_test.py                              all 7 emotions
#   python tools\camera\acting_test.py --only angry,disgust,fear    only these emotions
#   python tools\camera\acting_test.py --remake angry,disgust,fear  NO camera: rewrite the table of the last run with only
#                                                            the emotions that were really acted
# Output: results\model_v4c\acting_test.json + acting_test.md (numbers only)
# ============================================================

import argparse
import json
import os
import sys
import time
from collections import Counter

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from tools.datasets.prepare_kdef import OUT

LABELS = ["angry", "disgust", "fear", "happy", "neutral", "sad", "surprise"]
READY_SECONDS, COUNT_SECONDS = 6, 25
WINDOW = "Acting test - nothing is saved except counts (S = skip, Q = stop)"
# Face brightness = mean grey value (0 = black, 255 = white) of the face box in the camera frame, before any light
# fix. Under TOO_DARK the window warns. (My CNN's CLAHE light fix starts under config.CLAHE_DARK_BELOW = 40 on the
# 48 x 48 face; TOO_DARK is higher, so the warning comes BEFORE the face is really too dark.)
TOO_DARK = 60
TOO_FAR = config.MIN_FACE_SIZE_EMOTION        # faces smaller than this (px) are "far" faces in the live system


def load_candidates():
    from tensorflow.keras.models import load_model
    from models.classifier import compiled
    from tools.models.final_candidates import FILES, RESULT
    with open(RESULT) as f:
        result = json.load(f)
    cands = result["candidates"]
    needed = sorted({m for c in cands for m in c["models"]})
    runs = {m: compiled(load_model(os.path.join(config.MODELS_DIR, FILES[m]), compile=False)) for m in needed}
    return cands, runs, result["temperatures"]


def face_light(gray, box):
    """(mean brightness 0-255, face size in px = the shorter box side) of one face box - numbers only."""
    x, y, w, h = (int(v) for v in box[:4])
    crop = gray[max(0, y):max(0, y) + h, max(0, x):max(0, x) + w]
    return (float(crop.mean()) if crop.size else 0.0), int(min(w, h))


def light_warning(brightness, size):
    """The warning text for the window, or None when the face is bright and big enough."""
    if brightness < TOO_DARK:
        return "TOO DARK - put a lamp or window IN FRONT of you"
    if size < TOO_FAR:
        return "TOO FAR - come closer to the camera"
    return None


def read_face(frame, detector, prep):
    """The biggest face -> (box, 48x48 batch, straight?, brightness, size) or None. Memory only."""
    import cv2
    from core.head_pose import head_angles
    boxes = detector.detect(frame)
    if not boxes:
        return None
    i = max(range(len(boxes)), key=lambda k: boxes[k][2] * boxes[k][3])
    points = detector.last_landmarks[i] if i < len(detector.last_landmarks) else None
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    brightness, size = face_light(gray, boxes[i])
    face = prep.preprocess(gray, boxes[i], points)
    angles = head_angles(points)
    straight = angles is None or abs(angles[0]) < config.ENSEMBLE_FRONTAL_YAW
    batch = face.reshape(1, config.IMAGE_SIZE, config.IMAGE_SIZE, 1).astype(np.float32)
    return boxes[i], batch, straight, brightness, size


def draw(frame, lines, box=None):
    import cv2
    view = cv2.flip(frame, 1)                                            # mirror view: easier to act (screen only)
    if box is not None:
        x, y, w, h = box[:4]
        x = view.shape[1] - x - w
        cv2.rectangle(view, (x, y), (x + w, y + h), (60, 200, 255), 2)
    cv2.rectangle(view, (0, 0), (view.shape[1], 40 + 34 * len(lines)), (30, 20, 60), -1)
    for k, (text, colour) in enumerate(lines):
        cv2.putText(view, text, (16, 34 + 34 * k), cv2.FONT_HERSHEY_SIMPLEX, 0.9, colour, 2)
    cv2.imshow(WINDOW, view)
    return cv2.waitKey(1) & 0xFF


def run_camera(acted_list):
    import cv2
    from models.classifier import EmotionClassifier, temper
    from models.detector import FaceDetector
    from core.engine import open_camera
    from tools.models.final_candidates import mix
    cands, runs, temps = load_candidates()
    detector, prep = FaceDetector(), EmotionClassifier.__new__(EmotionClassifier)    # prep: only .preprocess()
    camera = open_camera(config.CAMERA_SOURCE)
    if not camera.isOpened():
        raise SystemExit("Camera not found. Plug in the W6 and close the Windows Camera app / the dashboard.")
    counts = {c["name"]: {e: Counter() for e in LABELS} for c in cands}
    frames = Counter()
    light = {e: {"brightness": [], "size": []} for e in LABELS}         # numbers only, per counted frame
    stopped = False
    try:
        for acted in acted_list:
            for phase, seconds in (("ready", READY_SECONDS), ("count", COUNT_SECONDS)):
                end = time.time() + seconds
                while time.time() < end:
                    ok, frame = camera.read()
                    if not ok:
                        continue
                    found = read_face(frame, detector, prep)
                    left = int(end - time.time()) + 1
                    lines = [(f"Show: {acted.upper()}   " + (f"get ready {left}s" if phase == "ready" else f"counting {left}s"),
                              (80, 220, 255) if phase == "ready" else (120, 255, 120))]
                    box = None
                    if found:
                        box, batch, straight, brightness, size = found
                        warning = light_warning(brightness, size)
                        lines.append((f"face brightness {brightness:.0f}/255 · size {size} px",
                                      (80, 80, 255) if warning else (200, 200, 200)))
                        if warning:
                            lines.append((warning, (80, 80, 255)))
                        p = {m: temper(EmotionClassifier.run(r, batch, True), temps[m]) for m, r in runs.items()}
                        for c in cands:
                            read = LABELS[int(mix(p, c, np.array([straight])).argmax())]
                            if phase == "count":
                                counts[c["name"]][acted][read] += 1
                            lines.append((f"{c['name'][:28]:28} {read}", (120, 255, 120) if read == acted else (255, 255, 255)))
                        if phase == "count":
                            frames[acted] += 1
                            light[acted]["brightness"].append(brightness)
                            light[acted]["size"].append(size)
                    else:
                        lines.append(("no face found - look at the camera", (80, 80, 255)))
                    key = draw(frame, lines, box)
                    if key == ord("q"):
                        stopped = True
                        break
                    if key == ord("s"):
                        break
                    del frame                                             # the picture is gone after this frame
                if stopped:
                    break
            if stopped:
                break
    finally:
        camera.release()
        cv2.destroyAllWindows()
    save(cands, counts, frames, stopped, light=light_summary(light))


def light_summary(light):
    """Per acted emotion: mean / lowest brightness, mean face size, % of frames too dark / too far (numbers only)."""
    out = {}
    for e, v in light.items():
        b, s = np.array(v["brightness"]), np.array(v["size"])
        if len(b):
            out[e] = {"brightness_mean": round(float(b.mean()), 1), "brightness_min": round(float(b.min()), 1),
                      "size_mean_px": round(float(s.mean()), 1), "too_dark_percent": round(100 * float((b < TOO_DARK).mean()), 1),
                      "too_far_percent": round(100 * float((s < TOO_FAR).mean()), 1)}
    return out


def save(cands, counts, frames, stopped, light=None, acted=None):
    """Writes acting_test.json + acting_test.md. acted = the emotions really acted (default: every one with frames)."""
    acted = [a for a in LABELS if frames[a] and (acted is None or a in acted)]
    result = {"date": time.strftime("%Y-%m-%d %H:%M"), "stopped_early": stopped, "frames_per_emotion": dict(frames),
              "acted": acted, "too_dark_below": TOO_DARK, "too_far_below_px": TOO_FAR, "light": light or {},
              "counts": {n: {a: dict(r) for a, r in per.items()} for n, per in counts.items()}, "correct_percent": {}}
    for n, per in counts.items():
        result["correct_percent"][n] = {a: (round(100 * per[a][a] / frames[a], 1) if frames[a] else None) for a in LABELS}
        result["correct_percent"][n]["mean of acted emotions"] = (
            round(float(np.mean([result["correct_percent"][n][a] for a in acted])), 1) if acted else None)
    with open(os.path.join(OUT, "acting_test.json"), "w") as f:
        json.dump(result, f, indent=2)
    write_markdown(result, [c["name"] for c in cands])


def write_markdown(result, names):
    acted, frames, counts = result["acted"], Counter(result["frames_per_emotion"]), result["counts"]
    lines = ["# Acting test (W6 camera, one person acting; counts only – no image or video saved)", "",
             f"{result['date']}. Acted emotions: {', '.join(acted)}. Frames counted: "
             f"{ {a: frames[a] for a in acted} }. One person acting is NOT a real classroom: this shows whether each "
             "model can 'see' an emotion at all, not its classroom accuracy.", "",
             "## % of frames read as the acted emotion", "", "| Acted | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for a in acted + ["mean of acted emotions"]:
        lines.append(f"| {a} | " + " | ".join(f"{result['correct_percent'][n][a]}%" if result['correct_percent'][n][a] is not None
                                             else "–" for n in names) + " |")
    lines += ["", "## What was read instead (most common wrong answer)", "", "| Acted | " + " | ".join(names) + " |",
              "|---|" + "---|" * len(names)]
    for a in acted:
        cells = []
        for n in names:
            wrong = sorted(((k, v) for k, v in counts[n].get(a, {}).items() if k != a), key=lambda kv: -kv[1])
            cells.append(f"{wrong[0][0]} {round(100 * wrong[0][1] / frames[a])}%" if wrong and frames[a] else "–")
        lines.append(f"| {a} | " + " | ".join(cells) + " |")
    light = result.get("light") or {}
    lines += ["", "## Light and face size (numbers only)", ""]
    if light:
        lines += [f"Too dark = face brightness under {result.get('too_dark_below', TOO_DARK)} of 255; too far = face under "
                  f"{result.get('too_far_below_px', TOO_FAR)} px.", "",
                  "| Acted | Brightness mean (lowest) | Face size mean | Too dark | Too far |", "|---|---|---|---|---|"]
        for a in acted:
            if a in light:
                v = light[a]
                lines.append(f"| {a} | {v['brightness_mean']} ({v['brightness_min']}) | {v['size_mean_px']} px | "
                             f"{v['too_dark_percent']}% | {v['too_far_percent']}% |")
        dark = [a for a in acted if a in light and light[a]["too_dark_percent"] > 50]
        if dark:
            lines += ["", f"**Warning: the face was too dark in most frames for {', '.join(dark)} – repeat in better light.**"]
    else:
        lines.append("Not measured in this run (brightness / size were added on 2026-11-20).")
    with open(os.path.join(OUT, "acting_test.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))


def remake(acted):
    """No camera: rewrite acting_test.json / .md of the last run with only the emotions that were really acted."""
    path = os.path.join(OUT, "acting_test.json")
    with open(path) as f:
        result = json.load(f)
    frames = Counter(result["frames_per_emotion"])
    result["acted"] = [a for a in LABELS if a in acted and frames[a]]
    for n, per in result["correct_percent"].items():
        per["mean of acted emotions"] = (round(float(np.mean([per[a] for a in result["acted"]])), 1)
                                         if result["acted"] else None)
    result["remade_with_only"] = result["acted"]
    with open(path, "w") as f:
        json.dump(result, f, indent=2)
    write_markdown(result, list(result["correct_percent"]))


def emotions(text):
    chosen = [e.strip().lower() for e in text.split(",") if e.strip()]
    wrong = [e for e in chosen if e not in LABELS]
    if wrong:
        raise SystemExit(f"Unknown emotion(s): {', '.join(wrong)}. Use: {', '.join(LABELS)}")
    return [e for e in LABELS if e in chosen]


def main():
    parser = argparse.ArgumentParser(description="Acting test - counts only, no images saved")
    parser.add_argument("--only", help="act only these emotions, e.g. angry,disgust,fear")
    parser.add_argument("--remake", help="no camera: rewrite the last results with only these acted emotions")
    args = parser.parse_args()
    if args.remake:
        remake(emotions(args.remake))
    else:
        run_camera(emotions(args.only) if args.only else LABELS)


if __name__ == "__main__":
    main()
