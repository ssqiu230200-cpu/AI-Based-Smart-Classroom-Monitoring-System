# ============================================================
# SMART CLASSROOM - Engagement rules, class statistics and alerts
# Only numbers are produced here (counts, %, times) - no images.
# ============================================================

import json
from collections import Counter

import numpy as np

import config
from core import head_pose

# Emotions and their engagement level come from models/labels.json (nothing hard-coded)
with open(config.LABELS_PATH) as f:
    MODEL_INFO = json.load(f)
EMOTIONS = MODEL_INFO["labels"]          # in the order the model outputs them

# Emotion -> engagement level (an ESTIMATE from facial expression, not a direct measurement)
ENGAGEMENT_MAP = {emotion: level.capitalize()
                  for level, emotions in MODEL_INFO["engagement"].items() for emotion in emotions}
missing = set(EMOTIONS) - set(ENGAGEMENT_MAP)
if missing:
    raise ValueError(f"models/labels.json: no engagement level for {sorted(missing)}")

# Points per level for the class engagement %
LEVEL_SCORE = {"High": 1.0, "Medium": 0.5, "Low": 0.0}


def is_participating(level):
    """Participating = High or Medium engagement."""
    return level in ("High", "Medium")


# ------------------------------------------------------------
# One student
# ------------------------------------------------------------

def update_student(track, probabilities, activity="lecture", now=None):
    """Adds a new prediction to the student's history and returns their smoothed state.
    Smoothing = average of the last SMOOTHING_WINDOW predictions ("window"), or an exponential moving average
    over about EMA_SECONDS ("ema", Step H), so one odd frame does not make the label flicker.
    probabilities None = no new emotion (face turned too far, too small, too dark / blurry): only the counters move on.
    now: the time in seconds (the camera loop gives it); None = one PREDICTION_INTERVAL after the last answer."""
    if probabilities is not None:
        probabilities = np.asarray(probabilities)
        track.history.append(probabilities)
        ema_update(track, probabilities, now)
    state = student_state(track, activity)
    track.observations += 1
    if state["participating"]:
        track.participating_observations += 1
    state["engaged_pct"] = 100 * track.participating_observations / track.observations
    return state


def ema_update(track, probabilities, now=None):
    """Exponential moving average (Step H, item 8): new = old + a x (answer - old), a = 1 - e^(-dt / EMA_SECONDS).
    dt = seconds since the last answer, so the smoothing lasts about EMA_SECONDS whatever the camera speed.
    An answer from 2 s ago counts e^-1 = 37% as much as the newest one; from 6 s ago only 5%."""
    old = getattr(track, "ema", None)
    last = getattr(track, "ema_time", None)
    dt = config.PREDICTION_INTERVAL if now is None or last is None else max(0.0, now - last)
    if old is None:
        track.ema = probabilities.copy()
    else:
        a = 1.0 - np.exp(-dt / config.EMA_SECONDS)
        track.ema = old + a * (probabilities - old)
    track.ema_time = now


def smoothed_probabilities(track):
    """The student's smoothed 7 probabilities: EMA (Step H) or the average of the last predictions (as before)."""
    if config.SMOOTHING == "ema" and getattr(track, "ema", None) is not None:
        return track.ema
    return np.mean(track.history, axis=0)


def confirm_step(track, now, v3, partner, mixed):
    """Step H, item 11: is the student's emotion CONFIRMED? Each model's answers are smoothed on their own (EMA over
    EMA_SECONDS, like the dashboard label): the smoothed v3 and the smoothed v4b give the same top emotion as the
    smoothed mix, and the mix (after temperature scaling) is at least CONFIRM_MIN_CONFIDENCE sure. A confirmed run
    that lasts CONFIRM_SECONDS gives track.confirmed_emotion (for capture) and track.confirmed_level (for the alert).
    For the level, both models only need the same engagement level (e.g. sad and fear are both Low).
    (Comparing every single answer was measured first: single answers disagree so often that no alert was left.)"""
    last = getattr(track, "confirm_time", None)
    dt = config.PREDICTION_INTERVAL if last is None else max(0.0, now - last)
    a = 1.0 - np.exp(-dt / config.EMA_SECONDS)
    smooth = getattr(track, "confirm_smooth", None) or {}
    for key, answer in (("v3", v3), ("partner", partner), ("mixed", mixed)):
        answer = np.asarray(answer, dtype=float)
        smooth[key] = answer.copy() if key not in smooth else smooth[key] + a * (answer - smooth[key])
    track.confirm_smooth, track.confirm_time = smooth, now
    v3, partner, mixed = smooth["v3"], smooth["partner"], smooth["mixed"]
    top3, top_partner, top = int(np.argmax(v3)), int(np.argmax(partner)), int(np.argmax(mixed))
    sure = float(mixed[top]) >= config.CONFIRM_MIN_CONFIDENCE
    emotion = EMOTIONS[top] if sure and top3 == top_partner == top else None
    levels = {ENGAGEMENT_MAP[EMOTIONS[i]] for i in (top3, top_partner, top)}
    level = ENGAGEMENT_MAP[EMOTIONS[top]] if sure and len(levels) == 1 else None
    track.confirm_runs = runs = getattr(track, "confirm_runs", {})
    for kind, key in (("emotion", emotion), ("level", level)):
        old = runs.get(kind)
        runs[kind] = None if key is None else (old if old and old[0] == key else (key, now))
    track.confirmed_emotion, track.confirmed_level = (
        run[0] if run and now - run[1] >= config.CONFIRM_SECONDS else None
        for run in (runs["emotion"], runs["level"]))


def student_state(track, activity="lecture"):
    """Current smoothed emotion + engagement of one student (without updating counters).
    With the multi-cue switches off (config.py) this is exactly the emotion-only rule."""
    head = head_pose.head_state(track) if head_pose.enabled() else None
    readable = bool(track.history) and head_pose.emotion_readable(track)
    if readable:
        average = smoothed_probabilities(track)
        index = int(np.argmax(average))
        emotion, confidence = EMOTIONS[index], float(average[index]) * 100
    else:
        emotion, confidence = None, 0.0            # "emotion not readable" (face turned to the side)
    emotion_level = ENGAGEMENT_MAP[emotion] if emotion else None
    level = engagement_level(emotion_level, head, activity)
    engaged_pct = (100 * track.participating_observations / track.observations
                   if track.observations else 0.0)
    state = {
        "id": track.id,
        "name": track.name,
        "box": track.box,
        "emotion": emotion,
        "confidence": confidence,
        "level": level,
        "participating": is_participating(level),
        "engaged_pct": engaged_pct,
    }
    if config.FAR_FACE_EMOTION:                    # Part 3: far faces (20-35 px) count half in the class percentages
        state["far"] = head_pose.is_far(track)
        state["weight"] = config.FAR_FACE_WEIGHT if state["far"] else 1.0
    # Side face (turned more than SIDE_FACE_YAW) with SIDE_FACE_EMOTION "uncertain": emotion shown with "?",
    # lower weight in the class percentages, never captured
    if emotion and head_pose.enabled() and not head_pose.hides_side_emotion() and head_pose.skips_side_faces() \
            and head_pose.side_face(track):
        state["side_emotion"] = True
        state["weight"] = min(state.get("weight", 1.0), config.SIDE_FACE_WEIGHT)
    if config.QUALITY_GATE:                        # Step H: this frame's face was too dark / blurry (no emotion)
        state["low_quality"] = getattr(track, "low_quality", None)
    if config.CONFIRM_GATE:                        # Step H: both models agree, sure enough, for CONFIRM_SECONDS
        checked = hasattr(track, "confirm_runs")   # not checked (demo mode, test tools) = as before
        state["confirmed_emotion"] = (track.confirmed_emotion if checked else emotion) if emotion else None
        # counts as Low for the alert: confirmed Low, or Low from the head direction alone (no CNN answer to check)
        state["alert_low"] = level == "Low" and (emotion is None or not checked or track.confirmed_level == "Low")
    if head_pose.enabled():                        # extra numbers only when the head direction is switched on
        state["head"] = head
        state["emotion_readable"] = readable
        state["too_small"] = head_pose.too_small(track)          # counted with the head direction only
        # Both rules at the same moment (upgrade Step D: observers vs emotion_only and multi_cue)
        state["levels"] = {model: engagement_level(emotion_level, head, activity, model)
                           for model in ("emotion_only", "multi_cue")}
    return state


def engagement_level(emotion_level, head, activity="lecture", model=None):
    """High / Medium / Low for one student.
    emotion_level: from my CNN's emotion (None = not readable). head: "facing" / "down" / "side" / None.
    - emotion_only (default): the emotion's level, as before.
    - multi_cue: score = 0.5 x emotion + 0.5 x head direction (weights in config.py).
    - emotion not readable: the head direction alone decides.
    model: "emotion_only" / "multi_cue" (None = config.ENGAGEMENT_MODEL)."""
    model = model or config.ENGAGEMENT_MODEL
    if head is None:
        return emotion_level or "Low"
    head_score = config.HEAD_STATE_SCORE[head]
    if head == "side" and activity == "group":
        head_score = config.HEAD_SIDE_SCORE_GROUP_WORK       # talking to a classmate is normal in group work
    if emotion_level is None:
        score = head_score
    elif model == "multi_cue":
        weights = config.MULTI_CUE_WEIGHTS
        score = (weights["emotion"] * config.EMOTION_LEVEL_SCORE[emotion_level]
                 + weights["head"] * head_score) / (weights["emotion"] + weights["head"])
    else:
        return emotion_level
    if score >= config.MULTI_CUE_HIGH:
        return "High"
    return "Medium" if score >= config.MULTI_CUE_MEDIUM else "Low"


# ------------------------------------------------------------
# Whole class
# ------------------------------------------------------------

def class_stats(students):
    """Class numbers from a list of student states (see student_state)."""
    total = len(students)
    levels = Counter(s["level"] for s in students)
    emotions = Counter(s["emotion"] for s in students if s["emotion"])     # readable emotions only
    high, medium, low = levels["High"], levels["Medium"], levels["Low"]

    if emotions:
        most_common, most_common_count = emotions.most_common(1)[0]
    else:
        most_common, most_common_count = None, 0

    # Part 3: every student counts with their weight (near face 1, far face FAR_FACE_WEIGHT = 0.5) in the percentages.
    # Without far faces all weights are 1, so the numbers are exactly as before. The counts stay whole students.
    weight = Counter()
    for s in students:
        weight[s["level"]] += s.get("weight", 1.0)
    weighted_total = sum(weight.values())

    stats = {
        "total": total,
        "high": high,
        "medium": medium,
        "low": low,
        "participating": high + medium,
        "not_participating": low,
        # (High x 1 + Medium x 0.5) / total x 100
        "engagement_pct": percent(weight["High"] * LEVEL_SCORE["High"] + weight["Medium"] * LEVEL_SCORE["Medium"],
                                  weighted_total),
        # Low / total x 100
        "low_share_pct": percent(weight["Low"], weighted_total),
        "participating_pct": percent(weight["High"] + weight["Medium"], weighted_total),
        "emotion_counts": {e: emotions[e] for e in EMOTIONS},
        "most_common_emotion": most_common,
        "most_common_count": most_common_count,
        # Emotions of the not-participating students, used for the alert's "main emotion"
        "low_emotion_counts": dict(Counter(s["emotion"] for s in students if s["level"] == "Low" and s["emotion"])),
    }
    if config.FAR_FACE_EMOTION:
        stats["far"] = sum(1 for s in students if s.get("far"))              # far faces (emotion read, half weight)
    if config.QUALITY_GATE:
        stats["low_quality"] = sum(1 for s in students if s.get("low_quality"))   # too dark / blurry this frame
    if config.CONFIRM_GATE:
        # Step H: the alert uses only CONFIRMED low students (both models agree, sure, for 2 s)
        alert_low = [s for s in students if s.get("alert_low", s["level"] == "Low")]
        stats["alert_low_pct"] = percent(sum(s.get("weight", 1.0) for s in alert_low), weighted_total)
        stats["alert_low"] = len(alert_low)
    # Head direction (only when switched on): "Facing N · Reading/writing N · Looking away N"
    if any("head" in s for s in students) or head_pose.enabled():
        heads = Counter(s.get("head") for s in students)
        stats["head_counts"] = {state: heads[state] for state in head_pose.STATES}
        stats["not_readable"] = sum(1 for s in students if s.get("emotion_readable") is False)
        stats["too_small"] = sum(1 for s in students if s.get("too_small"))   # of them: face too small (head only)
    return stats


def percent(part, total):
    """part / total x 100, or 0 when there are no students."""
    return 100 * part / total if total else 0.0


# ------------------------------------------------------------
# Alerts
# ------------------------------------------------------------

class Alert:
    """One low-engagement alert. Holds numbers only."""

    def __init__(self, number, started_at, fired_at, stats):
        self.number = number
        self.started_at = started_at        # when the low share first went above the threshold
        self.fired_at = fired_at            # when the alert was raised (after the trigger time)
        self.ended_at = None                # when it went back below (None = still active)
        self.peak_low_pct = stats["low_share_pct"]
        self.peak_not_participating = stats["not_participating"]
        self.peak_total = stats["total"]
        self.peak_at = fired_at
        self.low_emotion_counts = Counter()
        self.explain = None                 # reason numbers (core/explain.py, only when switched on)

    @property
    def active(self):
        return self.ended_at is None

    @property
    def status(self):
        return "Active" if self.active else "Resolved"

    def duration(self, now):
        """Length of the low period in seconds (until now if still active)."""
        return (self.ended_at if self.ended_at is not None else now) - self.started_at

    @property
    def main_emotion(self):
        """Most common emotion among not-participating students during the alert."""
        if not self.low_emotion_counts:
            return None
        return self.low_emotion_counts.most_common(1)[0][0]

    def add(self, now, stats):
        """Updates the alert with the latest class numbers."""
        self.low_emotion_counts.update(stats["low_emotion_counts"])
        if stats["low_share_pct"] > self.peak_low_pct:
            self.peak_low_pct = stats["low_share_pct"]
            self.peak_not_participating = stats["not_participating"]
            self.peak_total = stats["total"]
            self.peak_at = now


class AlertMonitor:
    """Raises an alert when the low-engagement share stays ABOVE the threshold
    for the trigger time, and resolves it when the share goes back down.
    threshold and trigger_seconds can be changed while running (Settings page)."""

    def __init__(self, threshold=config.ALERT_THRESHOLD, trigger_seconds=config.ALERT_TRIGGER_SECONDS):
        self.threshold = threshold
        self.trigger_seconds = trigger_seconds
        self.reset()

    def reset(self):
        """New session: clear all alerts."""
        self.alerts = []
        self.above_since = None     # time the share went above the threshold (None = below)

    @property
    def active_alert(self):
        if self.alerts and self.alerts[-1].active:
            return self.alerts[-1]
        return None

    def trigger_for(self, stats):
        """Small classes wait longer: with fewer than SMALL_CLASS_FACES faces one student is already 20%+."""
        if 0 < stats["total"] < config.SMALL_CLASS_FACES:
            return self.trigger_seconds * config.SMALL_CLASS_WAIT_FACTOR
        return self.trigger_seconds

    def pause(self, now):
        """Quiz / Exam or Video: low engagement is normal, so no alert. Ends an active alert.
        Returns "resolved" if one was ended."""
        self.above_since = None
        if self.active_alert:
            self.active_alert.ended_at = now
            return "resolved"
        return None

    def update(self, now, stats):
        """Call once per update with the time (seconds) and class_stats().
        Returns "started", "resolved" or None, so the caller can save the change."""
        # Step H: with CONFIRM_GATE only the confirmed low students count (alert_low_pct), else as before
        above = stats["total"] > 0 and stats.get("alert_low_pct", stats["low_share_pct"]) > self.threshold

        if not above:
            self.above_since = None
            if self.active_alert:
                self.active_alert.ended_at = now
                return "resolved"
            return None

        if self.above_since is None:
            self.above_since = now

        if self.active_alert:
            self.active_alert.add(now, stats)
            return None

        if now - self.above_since >= self.trigger_for(stats):
            alert = Alert(len(self.alerts) + 1, self.above_since, now, stats)
            alert.add(now, stats)
            self.alerts.append(alert)
            return "started"
        return None
