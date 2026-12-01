# ============================================================
# SMART CLASSROOM - Critical emotion capture: WHEN to capture and WHICH photo (Steps 3 + 3b)
#
# CaptureWatcher looks at every student SEPARATELY (anonymous ID from the tracker):
#   capture only when THAT student's own smoothed emotion is critical (sad / angry / fear / disgust)
#   with confidence ABOVE min_confidence (config.CAPTURE_MIN_CONFIDENCE = 0.55, the one place it is set).
# Never:
#   - a normal emotion (happy, surprise, neutral) - core/capture_rules.is_critical
#   - because the whole class is low: there is no class rule here at all, only per student
#   - a group or the full frame: only ONE student's face crop
#   - twice for the same student + emotion in one lesson (once_per_emotion)
#   - above the safety limit, or a face smaller than min_face_px (all 4 activities capture since 2026-11-24)
#
# Step 3b - the BEST photo, not the first one:
#   during those seconds only ONE candidate face crop per student is kept in memory, and replaced
#   when a better one comes. score = confidence x sharpness x face size x frontal face.
#   Skipped (the next frames are tried): too blurry, too dark / too bright, turned too far to the side.
#   When the time is reached the best candidate is handed over and the memory is cleared.
#
# It never touches the database: the crops go to the listener -> web/capture_service.py (background worker).
# Limitation: if tracking loses a student and gives a new ID, the same student could be captured once more.
# ============================================================

import math
from collections import Counter, deque

import cv2
import numpy as np

import config
from core import capture_rules
from core.engagement import EMOTIONS

# Part 2: the short reasons shown in "Why not captured" on Live Monitor (the page translates them)
WHY = ("low_confidence", "waiting", "dark", "bright", "blurry", "small", "turned", "cooldown", "limit")

CROP_MARGIN = 0.20             # face box + 20% on every side, so the whole face is in the photo
# Photo quality limits (on the 224 x 224 crop)
MIN_SHARPNESS = 40.0           # variance of the Laplacian: lower = blurry
GOOD_SHARPNESS = 300.0         # this sharp or more counts as fully sharp
TOO_DARK, TOO_BRIGHT = 40, 215 # average brightness (0-255)
GOOD_FACE_PX = 150             # this big or more counts as a full-size face
MAX_TURN = 0.35                # nose this far from the middle of the eyes (x eye distance) = turned to the side


class CaptureWatcher:
    def __init__(self):
        self.reset(None)

    def reset(self, plan):
        """New lesson. plan = None (no capture) or {"settings": {...}, "priority": {...}}."""
        self.plan = plan
        self.streaks = {}            # anon_id -> (emotion, time the streak started)
        self.candidates = {}         # anon_id -> best capture so far in this streak (memory only)
        self.captured = set()        # (anon_id, emotion) already captured in this lesson
        self.count = 0               # captures in this lesson (safety limit)
        self.skipped = Counter()     # why frames were not used: small / blurry / dark / bright / side
        self.frame_number = 0
        self.paused = False          # the lecturer pressed "Pause capture" on the Live Monitor
        # Part 2 ("reads" rule) - all in RAM only, cleared with the lesson
        self.reads = {}              # anon_id -> last 3 reads: deque of (time, emotion, confidence)
        self.last_read_time = {}     # anon_id -> time of the read already used
        self.buffer = {}             # anon_id -> face crops of critical reads in the last ~2 s (never on disk)
        self.last_capture = {}       # anon_id -> time of its last capture (60 s cooldown)
        self.last_capture_time = None
        self.why_not = None          # the last critical emotion that was NOT captured, and why
        self.error = None            # 2026-11-24: why capture is failing right now (shown on Live Monitor), or None

    def fail(self, reason):
        """A capture problem: printed ONCE per new reason (no flood in the console) and kept for the panel."""
        if reason != self.error:
            print(f"Capture problem: {reason}", flush=True)
        self.error = reason

    def set_paused(self, paused):
        """Pause / Resume capture: while paused nothing is captured and no candidate photo is kept."""
        self.paused = bool(paused)
        if self.paused:
            self.streaks.clear()
            self.candidates.clear()
            self.buffer.clear()
            self.reads.clear()

    @property
    def active(self):
        return self.plan is not None

    def _forget(self, anon_id):
        self.streaks.pop(anon_id, None)
        self.candidates.pop(anon_id, None)

    def update(self, now, students, visible_ids, frame, activity, landmarks=None, reads=None):
        """Called by the camera loop for every frame, BEFORE the boxes are drawn on it.
        landmarks: {anon_id: 5 face points} from YuNet (optional).
        reads: {anon_id: {"time", "probs" (7 calibrated probabilities), "yaw"}} - each face's newest CNN read
        (Part 2 "reads" rule; without it the old "seconds" rule is used).
        Returns the finished captures: {"anon_id", "emotion", "confidence" (0-1), "crop", "score"}."""
        if not self.active or self.paused:
            return []
        # 2026-11-24 (student): capture works in EVERY activity - Lecture, Group work, Quiz / Exam and Video.
        # (Before, Quiz and Video were skipped while the panel still said "ON" - nothing was captured there.)
        if config.CAPTURE_RULE == "reads" and reads is not None:
            return self._update_reads(now, students, visible_ids, frame, landmarks or {}, reads)
        settings, finished = self.plan["settings"], []
        # Speed: new candidate photos are checked only on every 3rd frame (when the CNN runs; the emotion
        # cannot change in between), so the capture costs the camera loop almost nothing
        self.frame_number += 1
        check_photos = (self.frame_number - 1) % config.PREDICT_EVERY_N_FRAMES == 0
        for student in students:
            anon_id, emotion = student["id"], student["emotion"]
            confidence = student["confidence"] / 100     # student_state gives 0-100
            # The emotion's learned limit (upgrade Step C, only when switched on), else the normal setting
            limit = self.plan.get("limits", {}).get(emotion, settings["min_confidence"])
            critical = (capture_rules.is_critical(emotion, self.plan["priority"])
                        and capture_rules.above_limit(confidence, limit) and anon_id in visible_ids)
            if not critical:
                self._forget(anon_id)                    # the streak is broken: start again next time
                continue
            if self.streaks.get(anon_id, (None,))[0] != emotion:
                self._forget(anon_id)
                self.streaks[anon_id] = (emotion, now)   # a new critical emotion starts now
            if settings["once_per_emotion"] and (anon_id, emotion) in self.captured:
                continue                                 # already captured: no more work for this student
            if self.count >= settings["max_per_lesson"]:
                continue
            if check_photos or anon_id not in self.candidates:
                self._consider(anon_id, emotion, confidence, student["box"], frame, settings,
                               (landmarks or {}).get(anon_id))
            if now - self.streaks[anon_id][1] >= settings["min_seconds"] and anon_id in self.candidates:
                best = self.candidates.pop(anon_id)      # hand over the best photo, clear the memory
                self.captured.add((anon_id, emotion))
                self.count += 1
                self.streaks[anon_id] = (emotion, now)   # (only matters when once_per_emotion is off)
                finished.append(best)
        return finished

    # ---------------- Part 2: the "reads" rule ----------------

    def limit_for(self, emotion):
        """The emotion's threshold: learned from the lecturers' "No" answers, else the normal setting
        (config.CAPTURE_MIN_CONFIDENCE = 0.55; a capture needs a confidence ABOVE it)."""
        return self.plan.get("limits", {}).get(emotion, self.plan["settings"]["min_confidence"])

    def _why(self, now, anon_id, emotion, reason, value=None):
        """Remembers why the last critical emotion was not captured (shown on Live Monitor, numbers only)."""
        self.why_not = {"time": now, "anon_id": anon_id, "emotion": emotion, "reason": reason,
                        "value": None if value is None else round(float(value), 2)}

    def _update_reads(self, now, students, visible_ids, frame, landmarks, reads):
        """2 of the last 3 reads of the same face = the same critical emotion with confidence >= its threshold
        (about 1-1.5 s): capture the crop with the highest confidence from the last ~2 s of that face."""
        settings, finished = self.plan["settings"], []
        boxes = {s["id"]: s["box"] for s in students}
        for anon_id in list(self.buffer):                 # faces that left: their crops are dropped at once
            if anon_id not in visible_ids:
                self.buffer.pop(anon_id, None)
        for anon_id, read in reads.items():
            if anon_id not in visible_ids or anon_id not in boxes or read.get("time") is None:
                continue
            if self.last_read_time.get(anon_id) == read["time"]:
                continue                                  # no new CNN answer for this face since the last frame
            self.last_read_time[anon_id] = read["time"]
            yaw = read.get("yaw")
            if yaw is not None and abs(yaw) > config.CAPTURE_MAX_TURN_DEGREES:
                # a side-face read is uncertain: it NEVER counts towards a capture (not even as 1 of the 3 reads)
                probs = np.asarray(read["probs"], dtype=float)
                emotion = EMOTIONS[int(np.argmax(probs))]
                if capture_rules.is_critical(emotion, self.plan["priority"]):
                    self._why(now, anon_id, emotion, "turned")
                continue
            probs = np.asarray(read["probs"], dtype=float)
            emotion = EMOTIONS[int(np.argmax(probs))]
            confidence = float(probs.max())
            history = self.reads.setdefault(anon_id, deque(maxlen=config.CAPTURE_READS_WINDOW))
            history.append((read["time"], emotion, confidence))
            if not capture_rules.is_critical(emotion, self.plan["priority"]):
                continue                                  # happy / neutral / surprise: never
            limit = self.limit_for(emotion)
            if not capture_rules.above_limit(confidence, limit):
                self._why(now, anon_id, emotion, "low_confidence", confidence)
                continue
            # this read is critical and sure enough: keep its face crop (RAM only) if the photo is usable
            crops = self.buffer.setdefault(anon_id, deque())
            reason = self._keep_crop(crops, read, emotion, confidence, probs, boxes[anon_id], frame, settings,
                                     landmarks.get(anon_id))
            while crops and read["time"] - crops[0]["time"] > config.CAPTURE_BUFFER_SECONDS:
                crops.popleft()
            # 2 of the last 3 reads: the same critical emotion, sure enough, and recent
            agreeing = sum(1 for t, e, c in history
                           if e == emotion and capture_rules.above_limit(c, limit)
                           and read["time"] - t <= config.CAPTURE_READS_MAX_AGE)
            if agreeing < config.CAPTURE_READS_NEEDED:
                self._why(now, anon_id, emotion, reason or "waiting", confidence)
                continue
            if now - self.last_capture.get(anon_id, float("-inf")) < config.CAPTURE_FACE_COOLDOWN_SECONDS:
                self._why(now, anon_id, emotion, "cooldown")
                continue
            if self.count >= settings["max_per_lesson"]:
                self._why(now, anon_id, emotion, "limit")
                continue
            usable = [c for c in crops if c["emotion"] == emotion]
            if not usable:
                self._why(now, anon_id, emotion, reason or "blurry", confidence)
                continue                                  # no usable photo in the last 2 s (dark / blurred / ...)
            best = max(usable, key=lambda c: c["confidence"])
            self.buffer.pop(anon_id, None)                # the other crops are dropped at once
            self.last_capture[anon_id] = now
            self.last_capture_time = now
            self.count += 1
            finished.append({"anon_id": anon_id, "emotion": emotion, "confidence": best["confidence"],
                             "crop": best["crop"], "score": best["confidence"], "position": best.get("position"),
                             "probabilities": [round(float(p), 4) for p in best["probs"]]})
        return finished

    def _keep_crop(self, crops, read, emotion, confidence, probs, box, frame, settings, points):
        """Crops this face from the frame of the read, checks it, and keeps it in RAM. Returns a reason or None."""
        if min(box[2], box[3]) < settings["min_face_px"]:
            return "small"
        yaw = read.get("yaw")
        if yaw is not None and abs(yaw) > config.CAPTURE_MAX_TURN_DEGREES:
            return "turned"
        crop = crop_face(frame, box, settings["size_px"], settings["min_face_px"])
        _, reason = photo_quality(crop, box, points if yaw is None else None)
        if reason:
            return "turned" if reason == "side" else reason
        crops.append({"time": read["time"], "emotion": emotion, "confidence": confidence, "probs": probs,
                      "crop": crop, "position": seat_position(box, frame.shape[1], frame.shape[0])})
        return None

    def status(self):
        """For the capture status panel on Live Monitor: numbers and short reason keys only."""
        return {"count": self.count, "last_capture_time": self.last_capture_time,
                "why_not": dict(self.why_not) if self.why_not else None, "error": self.error,
                "limit_reached": bool(self.plan) and self.count >= self.plan["settings"]["max_per_lesson"]}

    def _consider(self, anon_id, emotion, confidence, box, frame, settings, points):
        """Crops this frame's face, checks its quality and keeps it if it is the best so far."""
        if min(box[2], box[3]) < settings["min_face_px"]:
            self.skipped["small"] += 1
            return
        crop = crop_face(frame, box, settings["size_px"], settings["min_face_px"])
        quality, reason = photo_quality(crop, box, points)
        if reason:
            self.skipped[reason] += 1
            return
        score = confidence * quality
        old = self.candidates.get(anon_id)
        if old is None or score > old["score"]:
            self.candidates[anon_id] = {"anon_id": anon_id, "emotion": emotion, "confidence": confidence,
                                        "crop": crop, "score": score}


SEAT_ROWS = ("back", "middle", "front")          # top third of the picture = back row (the camera is at the front)
SEAT_SIDES = ("left", "centre", "right")         # as the teacher sees the camera picture


def seat_position(box, frame_w, frame_h):
    """Where the face is in the camera view, e.g. "front-left" - from the face box only (no name, no identity).
    Faces lower in the picture are nearer the camera = front row."""
    x, y, w, h = box
    col = min(2, max(0, int(3 * (x + w / 2) / max(1, frame_w))))
    row = min(2, max(0, int(3 * (y + h / 2) / max(1, frame_h))))
    return f"{SEAT_ROWS[row]}-{SEAT_SIDES[col]}"


def crop_face(frame, box, size_px, min_face_px):
    """ONE face: box + 20% margin, made square, kept inside the frame, resized to size_px x size_px.
    Returns a new small picture (a copy - never the full frame), or None if the face is too small."""
    x, y, w, h = box
    if min(w, h) < min_face_px:
        return None
    side = int(max(w, h) * (1 + 2 * CROP_MARGIN))
    centre_x, centre_y = x + w // 2, y + h // 2
    frame_h, frame_w = frame.shape[:2]
    side = min(side, frame_w, frame_h)
    left = min(max(0, centre_x - side // 2), frame_w - side)
    top = min(max(0, centre_y - side // 2), frame_h - side)
    face = frame[top:top + side, left:left + side]
    return cv2.resize(face, (size_px, size_px), interpolation=cv2.INTER_AREA)


def photo_quality(crop, box, points=None):
    """(quality 0-1, None) for a usable photo, or (0, reason) with reason = dark / bright / blurry / side.
    quality = sharpness x face size x frontal face (each 0-1)."""
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    brightness = float(gray.mean())
    if brightness < TOO_DARK:
        return 0.0, "dark"
    if brightness > TOO_BRIGHT:
        return 0.0, "bright"
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    if sharpness < MIN_SHARPNESS:
        return 0.0, "blurry"
    frontal = frontal_score(points, box[2])
    if frontal is None:
        return 0.0, "side"
    size = min(1.0, min(box[2], box[3]) / GOOD_FACE_PX)
    return min(1.0, sharpness / GOOD_SHARPNESS) * size * frontal, None


def frontal_score(points, face_width):
    """1.0 = looks straight at the camera, lower = turned; None = turned too far to the side.
    Uses YuNet's points: the nose should be in the middle between the two eyes.
    Without points (Haar Cascade) every face counts as frontal (1.0)."""
    if not points:
        return 1.0
    (right_x, right_y), (left_x, left_y), (nose_x, _) = points[0], points[1], points[2]
    eye_distance = math.dist((right_x, right_y), (left_x, left_y))
    if eye_distance < 0.2 * face_width:               # eyes almost on top of each other = profile
        return None
    turn = abs(nose_x - (right_x + left_x) / 2) / eye_distance
    return None if turn > MAX_TURN else 1.0 - turn
