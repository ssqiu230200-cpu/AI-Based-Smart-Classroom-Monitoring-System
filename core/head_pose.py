# ============================================================
# SMART CLASSROOM - Head direction from YuNet's 5 face points (upgrade Step A)
# No new model: YuNet already gives the 2 eyes, the nose tip and the 2 mouth corners.
# Simple face geometry turns them into two angles:
#   yaw   = turned left / right   (the nose moves away from the middle between the eyes)
#   pitch = head up / down        (the nose moves down towards the mouth when the head goes down)
# and one of three head states:
#   "facing" = looking at the board · "down" = reading / writing · "side" = looking away
# Only numbers are kept (two angles per student, last 10 frames). Nothing is saved.
# ============================================================

import math
from collections import deque

import config

STATES = ("facing", "down", "side")


def enabled():
    """True when something needs the head direction (each part has its own switch in config.py)."""
    return (config.HEAD_POSE or config.ENGAGEMENT_MODEL == "multi_cue" or config.SIDE_FACE_SKIP
            or config.MODEL_MODE == "ensemble_pose")


def skips_side_faces():
    """Faces turned more than SIDE_FACE_YAW give no emotion: the side-face rule, or always in ensemble_pose
    (upgrade Step G: beyond the limit even v4 is not reliable)."""
    return config.SIDE_FACE_SKIP or config.MODEL_MODE == "ensemble_pose"


def head_angles(points):
    """(yaw, pitch) in degrees from YuNet's 5 points, or None when there are no points (Haar).
    points: right eye, left eye, nose tip, right mouth corner, left mouth corner (as YuNet gives them).
    yaw > 0 / < 0 = turned to one side or the other; pitch > 0 = head down, < 0 = head up."""
    if not points or len(points) < 5:
        return None
    (rx, ry), (lx, ly) = points[0], points[1]
    eye_distance = math.dist((rx, ry), (lx, ly))
    if eye_distance < 1:
        return None
    # 1. Undo the head tilt (roll), so "left/right" and "up/down" are measured along the face
    roll = math.atan2(ly - ry, lx - rx)
    cos, sin = math.cos(-roll), math.sin(-roll)
    mid_x, mid_y = (rx + lx) / 2, (ry + ly) / 2

    def straight(x, y):
        return ((x - mid_x) * cos - (y - mid_y) * sin, (x - mid_x) * sin + (y - mid_y) * cos)

    nose = straight(*points[2])
    mouth = [(a + b) / 2 for a, b in zip(straight(*points[3]), straight(*points[4]))]
    if mouth[1] <= 1:                                   # mouth not below the eyes: the points are wrong
        return None
    # 2. Pitch: where the nose tip is between the eye line (0) and the mouth line (1).
    #    Front faces: 0.57; head down -> the nose comes closer to the mouth line.
    height = nose[1] / mouth[1]
    pitch = math.degrees(math.atan(config.HEAD_PITCH_FACTOR * (height - config.HEAD_PITCH_NEUTRAL)))
    # 3. Yaw: the nose tip sticks out in front of the face, so when the head turns it moves sideways.
    #    It is compared with the face's middle point at nose height (between the eye line and the mouth
    #    line), which does not move when the head goes up / down:
    #    offset / eye distance = (nose depth / eye distance) x cos(pitch) x tan(yaw)
    middle_x = mouth[0] * config.HEAD_PITCH_NEUTRAL          # the eye midpoint is x = 0
    offset = (nose[0] - middle_x) / eye_distance / max(math.cos(math.radians(pitch)), 0.3)
    yaw = math.degrees(math.atan(config.HEAD_YAW_FACTOR * offset))
    return yaw, pitch


def state_from_angles(yaw, pitch):
    """One of STATES. Turned to the side counts first (a turned face can also look a bit down)."""
    if abs(yaw) > config.HEAD_SIDE_YAW:
        return "side"
    if pitch > config.HEAD_DOWN_PITCH:
        return "down"
    return "facing"


def observe(track, points):
    """Adds this frame's angles to the student's short history (last SMOOTHING_WINDOW frames).
    track.side_now tells the camera loop whether THIS frame's face is too far to the side for the CNN."""
    if not hasattr(track, "head"):
        track.head = deque(maxlen=config.SMOOTHING_WINDOW)
    angles = head_angles(points)
    track.side_now = bool(angles) and abs(angles[0]) > config.SIDE_FACE_YAW
    track.yaw_now = angles[0] if angles else None          # this frame's head turn (v3 / v4 weights, Step G)
    if angles:
        track.head.append(angles)


def smoothed(track):
    """(yaw, pitch) averaged over the last frames, or None (no points yet / Haar)."""
    history = getattr(track, "head", None)
    if not history:
        return None
    return (sum(a[0] for a in history) / len(history), sum(a[1] for a in history) / len(history))


def head_state(track):
    """The student's smoothed head state, or None."""
    angles = smoothed(track)
    return state_from_angles(*angles) if angles else None


def is_far(track):
    """Final upgrade Part 3: a FAR face (smaller than MIN_FACE_SIZE_EMOTION, 36 px) - only when FAR_FACE_EMOTION is on.
    Its emotion is read (v3 + v4b learned small faces), shown as "Far" and counted with half weight."""
    return config.FAR_FACE_EMOTION and min(track.box[2], track.box[3]) < config.MIN_FACE_SIZE_EMOTION


def too_small(track):
    """Two face sizes (Step F): a face smaller than MIN_FACE_SIZE_EMOTION is counted with its head direction only -
    my CNN is not reliable below about 36 px. Only when the head direction is measured for this face (else, e.g.
    Haar without face points: as before, the emotion is read). With FAR_FACE_EMOTION on (Part 3) no face is too
    small any more: far faces get an emotion (is_far)."""
    return (not config.FAR_FACE_EMOTION and enabled() and bool(getattr(track, "head", None))
            and min(track.box[2], track.box[3]) < config.MIN_FACE_SIZE_EMOTION)


def hides_side_emotion():
    """True = a face turned beyond SIDE_FACE_YAW gets no emotion at all (the old way, SIDE_FACE_EMOTION "hidden").
    With "uncertain" the emotion is read and shown with a "?" (side_face)."""
    return skips_side_faces() and config.SIDE_FACE_EMOTION != "uncertain"


def side_face(track):
    """True when the face is (on average) turned more than SIDE_FACE_YAW: its emotion is uncertain."""
    angles = smoothed(track)
    return bool(angles) and abs(angles[0]) > config.SIDE_FACE_YAW


def emotion_readable(track):
    """False when the face is too small, or (on average) turned so far that my CNN's emotion is not used."""
    if too_small(track):
        return False
    if not hides_side_emotion():
        return True
    return not side_face(track)
