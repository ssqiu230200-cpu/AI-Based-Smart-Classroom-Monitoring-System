# ============================================================
# SMART CLASSROOM - Camera Setup Assistant (camera upgrade 2)
# Before a lesson: reads the camera for a few seconds (pictures in MEMORY only, thrown away at once) and tells
# the teacher in numbers: faces found, face sizes (near / far / too small), lighting, blur and speed (FPS),
# with plain advice ("raise the camera", "close the curtains", "move closer"). Nothing is saved - no picture,
# no face, and not even the numbers (they are only shown on the page).
# ============================================================

import time

import cv2
import numpy as np

import config
from core.head_pose import head_angles
from core.quality import sharpness

DARK_BELOW = 60              # average face brightness (0-255) under this = too dark
BRIGHT_ABOVE = 215           # faces over this = too bright (direct sun)
BACKLIGHT_RATIO = 0.65       # faces darker than 65% of the background around them = backlight
BLURRY_SHARE = 0.4           # 40% of the faces or more blurry -> "blurry"
FAR_SHARE = 0.4              # 40% of the faces far or too small -> "move closer"
CAMERA_LOW_PITCH = -15       # students look UP at the camera on average (degrees) -> raise it
CAMERA_HIGH_PITCH = 25       # students look strongly DOWN at it -> lower it
MIN_FPS = 6.0


def surroundings(gray, box):
    """Average brightness of the area around a face (2 face widths), the face itself left out."""
    x, y, w, h = box[:4]
    x0, y0 = max(0, x - w), max(0, y - h)
    x1, y1 = min(gray.shape[1], x + 2 * w), min(gray.shape[0], y + 2 * h)
    area = gray[y0:y1, x0:x1].astype(np.float64)
    total, count = area.sum(), area.size
    face = gray[max(0, y):y + h, max(0, x):x + w].astype(np.float64)
    rest = count - face.size
    return float((total - face.sum()) / rest) if rest > 0 else float(area.mean())


def frame_numbers(frame, faces, points, too_small):
    """The numbers of ONE picture (it is not kept)."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    face_light, around, sharp, pitches = [], [], [], []
    near = far = 0
    for box, face_points in zip(faces, points or [None] * len(faces)):
        x, y, w, h = box[:4]
        crop = gray[max(0, y):y + h, max(0, x):x + w]
        if crop.size == 0:
            continue
        near += min(w, h) >= config.MIN_FACE_SIZE_EMOTION
        far += min(w, h) < config.MIN_FACE_SIZE_EMOTION
        face_light.append(float(crop.mean()))
        around.append(surroundings(gray, box))
        small = cv2.resize(crop, (48, 48), interpolation=cv2.INTER_AREA) if min(crop.shape) > 48 else crop
        sharp.append(sharpness(small))
        angles = head_angles(face_points)
        if angles:
            pitches.append(angles[1])
    return {"faces": len(faces), "near": near, "far": far, "too_small": too_small,
            "picture_light": float(gray.mean()), "face_light": face_light, "around": around,
            "sharpness": sharp, "pitch": pitches}


def summary(frames, seconds, width, height):
    """All pictures together -> the numbers for the page + advice keys (texts: translations, page camera_setup)."""
    count = lambda key: int(round(float(np.median([f[key] for f in frames])))) if frames else 0
    faces, near, far, small = count("faces"), count("near"), count("far"), count("too_small")
    face_light = [v for f in frames for v in f["face_light"]]
    around = [v for f in frames for v in f["around"]]
    sharp = [v for f in frames for v in f["sharpness"]]
    pitches = [v for f in frames for v in f["pitch"]]
    picture = float(np.mean([f["picture_light"] for f in frames])) if frames else 0.0
    light_face = float(np.median(face_light)) if face_light else None
    light_around = float(np.median(around)) if around else None
    blurry = float(np.mean([s < config.QUALITY_MIN_SHARPNESS for s in sharp])) if sharp else None
    pitch = float(np.median(pitches)) if pitches else None
    fps = len(frames) / seconds if seconds > 0 else 0.0

    if light_face is None:
        lighting = "too_dark" if picture < DARK_BELOW else "unknown"
    elif light_face < DARK_BELOW:
        lighting = "too_dark"
    elif light_face > BRIGHT_ABOVE:
        lighting = "too_bright"
    elif light_around and light_face < BACKLIGHT_RATIO * light_around:
        lighting = "backlight"
    else:
        lighting = "good"

    advice = []
    if faces == 0:
        advice.append("no_faces")
    if faces and (far + small) / max(1, faces + small) >= FAR_SHARE:
        advice.append("move_closer")
    if small >= 3 and width < 1920:
        advice.append("higher_resolution")
    if lighting in ("too_dark", "too_bright", "backlight"):
        advice.append(lighting)
    if blurry is not None and blurry >= BLURRY_SHARE:
        advice.append("blurry")
    if pitch is not None and pitch < CAMERA_LOW_PITCH:
        advice.append("raise_camera")
    if pitch is not None and pitch > CAMERA_HIGH_PITCH:
        advice.append("lower_camera")
    if fps < MIN_FPS:
        advice.append("slow")
    if not advice:
        advice.append("all_good")
    return {"faces": faces, "near": near, "far": far, "too_small": small,
            "lighting": lighting, "face_brightness": None if light_face is None else round(light_face),
            "background_brightness": None if light_around is None else round(light_around),
            "picture_brightness": round(picture),
            "blurry_pct": None if blurry is None else round(100 * blurry),
            "head_pitch": None if pitch is None else round(pitch),
            "fps": round(fps, 1), "resolution": f"{width}x{height}", "frames": len(frames), "advice": advice}


def run_check(camera, detector, classifier=None, seconds=3.0, max_frames=40):
    """Reads the camera for `seconds`, with the same detection (and CNN every N frames) as a lesson, so the FPS
    is the lesson's speed. Every picture is processed in memory and thrown away. Returns summary()."""
    frames, width, height = [], 0, 0
    start = time.perf_counter()
    while time.perf_counter() - start < seconds and len(frames) < max_frames:
        ok, frame = camera.read()
        if not ok or frame is None:
            break
        height, width = frame.shape[:2]
        faces = detector.detect(frame)
        if classifier is not None and faces and len(frames) % config.PREDICT_EVERY_N_FRAMES == 0:
            classifier.predict(frame, faces)            # only for the speed - the emotions are not used
        frames.append(frame_numbers(frame, faces, detector.last_landmarks, detector.last_too_small))
        del frame
    return summary(frames, time.perf_counter() - start, width, height)
