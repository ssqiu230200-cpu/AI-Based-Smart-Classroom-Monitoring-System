# ============================================================
# SMART CLASSROOM - Explainable alerts (upgrade Step B)
# Every alert and every Watch / Act Coach message gets ONE short reason, made only from the class
# numbers of the last minute (never one student, never a picture):
#   "Why low: 58% looking away · 30% sad · sad rising"
# The numbers are kept with the alert (database) and the dashboard writes the sentence in the
# teacher's language from them. Switch: config.EXPLAIN_ALERTS (False = everything as before).
# ============================================================

import config
from core.engagement import ENGAGEMENT_MAP

# Emotions that give a Low engagement level (sad, angry, fear, disgust - from models/labels.json)
LOW_EMOTIONS = [emotion for emotion, level in ENGAGEMENT_MAP.items() if level == "Low"]


def _records(timeline, now, newest_age, oldest_age):
    """Records with faces between newest_age and oldest_age seconds ago."""
    return [r for r in timeline if r["total"] > 0 and newest_age <= now - r["time"] <= oldest_age]


def _pct(part, total):
    return round(100 * part / total, 1) if total else 0.0


def emotion_shares(records):
    """% of the faces showing each low emotion in these records."""
    faces = sum(r["total"] for r in records)
    return {e: _pct(sum(r["emotion_counts"].get(e, 0) for r in records), faces) for e in LOW_EMOTIONS}


def reason_numbers(timeline, now):
    """The numbers behind an alert / Coach message, from the last minute (None if there are no faces).
    {"low_pct", "emotions" {low emotion: % of faces}, "top_emotion", "top_emotion_pct",
     "rising", "rising_points", "head" {facing/down/side: %} or None, "not_readable_pct" or None}"""
    recent = _records(timeline, now, 0, config.EXPLAIN_WINDOW_SECONDS)
    if not recent:
        return None
    faces = sum(r["total"] for r in recent)
    shares = emotion_shares(recent)
    top = max(LOW_EMOTIONS, key=lambda e: shares[e])
    numbers = {
        "low_pct": _pct(sum(r["low"] for r in recent), faces),
        "emotions": {e: pct for e, pct in shares.items() if pct > 0},
        "top_emotion": top if shares[top] >= config.EXPLAIN_MIN_PCT else None,
        "top_emotion_pct": shares[top],
        "rising": None,
        "rising_points": 0.0,
        "head": None,
        "not_readable_pct": None,
    }
    # Rising: a low emotion clearly more common now than a few minutes ago
    earlier = _records(timeline, now, config.EXPLAIN_RISE_FROM_SECONDS, config.EXPLAIN_RISE_TO_SECONDS)
    if earlier:
        before = emotion_shares(earlier)
        change = {e: shares[e] - before[e] for e in LOW_EMOTIONS}
        rising = max(LOW_EMOTIONS, key=lambda e: change[e])
        if change[rising] >= config.EXPLAIN_RISE_POINTS:
            numbers["rising"], numbers["rising_points"] = rising, round(change[rising], 1)
    # Head direction (only when it is switched on, upgrade Step A)
    with_head = [r for r in recent if "head_counts" in r]
    if with_head:
        head_faces = sum(r["total"] for r in with_head)
        numbers["head"] = {state: _pct(sum(r["head_counts"][state] for r in with_head), head_faces)
                           for state in ("facing", "down", "side")}
        numbers["not_readable_pct"] = _pct(sum(r.get("not_readable", 0) for r in with_head), head_faces)
        numbers["too_small_pct"] = _pct(sum(r.get("too_small", 0) for r in with_head), head_faces)
    with_far = [r for r in recent if "far" in r]               # Part 3: far faces (emotion read, half weight)
    if with_far:
        numbers["far_pct"] = _pct(sum(r["far"] for r in with_far), sum(r["total"] for r in with_far))
    with_quality = [r for r in recent if "low_quality" in r]   # Step H: faces too dark / blurry for an emotion
    if with_quality:
        numbers["low_quality_pct"] = _pct(sum(r["low_quality"] for r in with_quality),
                                          sum(r["total"] for r in with_quality))
    return numbers


def reason_parts(numbers):
    """The short reason as (key, values) pieces - the dashboard translates the same keys."""
    if not numbers:
        return []
    parts = []
    head = numbers.get("head")
    if head and head["side"] >= config.EXPLAIN_MIN_PCT:
        parts.append(("looking_away", {"pct": round(head["side"])}))
    if numbers.get("top_emotion"):
        parts.append(("emotion_pct", {"pct": round(numbers["top_emotion_pct"]), "em": numbers["top_emotion"]}))
    if numbers.get("rising"):
        parts.append(("rising", {"em": numbers["rising"]}))
    if (numbers.get("not_readable_pct") or 0) >= config.EXPLAIN_MIN_PCT:
        parts.append(("not_readable", {"pct": round(numbers["not_readable_pct"])}))
    if not parts:
        parts.append(("low_share", {"pct": round(numbers["low_pct"])}))
    return parts[:3]


ENGLISH = {"looking_away": "{pct}% looking away", "emotion_pct": "{pct}% {em}", "rising": "{em} rising",
           "not_readable": "{pct}% emotion not readable", "low_share": "{pct}% low engagement"}


def reason_text(numbers):
    """English sentence (saved with the alert, e.g. for exports): 'Why low: 58% looking away · 30% sad'."""
    parts = [ENGLISH[key].format(**values) for key, values in reason_parts(numbers)]
    return f"Why low: {' · '.join(parts)}" if parts else None
