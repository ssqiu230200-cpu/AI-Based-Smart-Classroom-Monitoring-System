# ============================================================
# SMART CLASSROOM - Instant feedback on Live Monitor (Part 1 B)
#
# The Coach speaks at most every few minutes. This small watcher reacts AT ONCE when the
# class changes quickly, with a small banner (no sound by default) and ONE short tip:
#
#   negative_rise     sad + angry + fear + disgust (estimated) rise quickly,
#                     e.g. 10% -> 30% within 1-2 minutes
#   engagement_drop   estimated class engagement drops quickly (e.g. 70% -> 50%)
#   capture           a critical emotion was captured for the lecturer's review (Part 2)
#
# Rules: 2 minutes cooldown per alert type, "Mute for this lesson", nothing during a quiz /
# video (like the Coach). It works on CLASS numbers only (never one student) and costs almost
# nothing: once per second it averages the last ~2 minutes of per-second records.
# ============================================================

import threading
import time

import config

NEGATIVE = ("sad", "angry", "fear", "disgust")

# One short tip per situation (English here; the page shows them in the teacher's language)
TIPS = {
    "sad_fear": "Slow down and give an example.",
    "angry_disgust": "Take a short break or change the method.",
    "engagement_drop": "Ask the class a quick question.",
    "capture": "Review it later on the Review page.",
}


def window(timeline, now, newest_age, oldest_age):
    """Records with faces between newest_age and oldest_age seconds ago."""
    return [r for r in timeline if r["total"] > 0 and newest_age <= now - r["time"] <= oldest_age]


def negative_share(records):
    """% of the faces with an emotion that show sad / angry / fear / disgust (estimated), or None."""
    read = sum(sum(r.get("emotion_counts", {}).values()) for r in records)
    if not read:
        return None
    return 100 * sum(r.get("emotion_counts", {}).get(e, 0) for r in records for e in NEGATIVE) / read


def engagement(records):
    return sum(r["engagement_pct"] for r in records) / len(records) if records else None


def main_negative(records):
    """'sad_fear' or 'angry_disgust': which group of negative emotions is bigger now."""
    count = lambda emotions: sum(r.get("emotion_counts", {}).get(e, 0) for r in records for e in emotions)
    return "angry_disgust" if count(("angry", "disgust")) > count(("sad", "fear")) else "sad_fear"


def clock(moment):
    return time.strftime("%H:%M", time.localtime(moment))


class InstantFeedback:
    def __init__(self):
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        """New lesson: no alerts, not muted."""
        with self.lock:
            self.alerts = []                # every instant alert of this lesson (newest last)
            self.last_by_kind = {}          # kind -> time of the last alert of that kind
            self.muted = False

    def mute(self, muted=True):
        """'Mute for this lesson' (also 'Unmute'). Alerts are still saved, but not shown."""
        with self.lock:
            self.muted = bool(muted)

    # ---------------- every second (engine loop) ----------------

    def update(self, now, timeline, activity="lecture"):
        """Returns a NEW instant alert (dict) or None. timeline: the last ~3 minutes of per-second records."""
        if not config.INSTANT_FEEDBACK or activity in config.QUIET_ACTIVITIES:
            return None
        recent = window(timeline, now, 0, config.INSTANT_RECENT_SECONDS)
        before = window(timeline, now, config.INSTANT_BEFORE_FROM_SECONDS, config.INSTANT_BEFORE_TO_SECONDS)
        # enough seconds with faces in both windows, so one odd second never starts an alert
        if len(recent) < config.INSTANT_MIN_SECONDS or len(before) < config.INSTANT_MIN_SECONDS:
            return None

        neg_now, neg_before = negative_share(recent), negative_share(before)
        if (neg_now is not None and neg_before is not None and neg_now >= config.INSTANT_NEGATIVE_MIN_PCT
                and neg_now - neg_before >= config.INSTANT_NEGATIVE_RISE_POINTS):
            group = main_negative(recent)
            return self._fire("negative_rise", now, {"before": round(neg_before), "now": round(neg_now),
                                                      "group": group}, TIPS[group])

        e_now, e_before = engagement(recent), engagement(before)
        if e_before - e_now >= config.INSTANT_ENGAGEMENT_DROP_POINTS:
            return self._fire("engagement_drop", now, {"before": round(e_before), "now": round(e_now)},
                              TIPS["engagement_drop"])
        return None

    def capture_happened(self, now, emotion):
        """Part 2: a critical emotion was captured (only the emotion name and the time - never the photo)."""
        if not config.INSTANT_FEEDBACK:
            return None
        return self._fire("capture", now, {"emotion": emotion}, TIPS["capture"])

    # ---------------- message ----------------

    def _fire(self, kind, now, numbers, tip):
        with self.lock:
            if now - self.last_by_kind.get(kind, float("-inf")) < config.INSTANT_COOLDOWN_SECONDS:
                return None                                         # same type less than 2 minutes ago
            self.last_by_kind[kind] = now
            alert = {"kind": kind, "time": now, "clock": clock(now), "numbers": numbers,
                     "message": message_text(kind, numbers, clock(now)), "tip": tip,
                     "shown": not self.muted, "sound": config.INSTANT_FEEDBACK_SOUND and not self.muted}
            self.alerts.append(alert)
            return dict(alert)

    def snapshot(self):
        with self.lock:
            return {"enabled": config.INSTANT_FEEDBACK, "muted": self.muted,
                    "latest": dict(self.alerts[-1]) if self.alerts else None, "count": len(self.alerts)}


def message_text(kind, numbers, at):
    """One short English sentence (translated on the page). Always "estimated" for emotions / engagement."""
    if kind == "negative_rise":
        return (f"Negative emotions (estimated) rose quickly: {numbers['before']}% → {numbers['now']}% "
                f"in the last 2 minutes.")
    if kind == "engagement_drop":
        return f"Estimated engagement dropped quickly: {numbers['before']}% → {numbers['now']}%."
    return f"A negative emotion ({numbers['emotion']}) was captured at {at}. Review it later."
