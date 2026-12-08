# ============================================================
# SMART CLASSROOM - Online AI for advice text (Gemini or Claude)
#
#   my CNN sees the faces -> class NUMBERS -> online AI -> advice text for the teacher
#
# - Only numbers go to the AI: never images, faces, names, student IDs or emails.
# - One setting switches the provider: config.AI_PROVIDER = "gemini" / "claude" / "off".
# - API keys come from .env only and are never printed or logged.
# - Never blocks the dashboard: no package, no key, no internet, slower than
#   AI_TIMEOUT_SECONDS, or a bad answer -> returns None, and the rule-based
#   advisor (core/advisor.py) is used instead.
# - The packages (google-genai / anthropic) are optional: imported only when used.
# ============================================================

import json
import os
import threading
import time
from importlib.util import find_spec

import config
from core.ai_prompts import load_tips, suggestions_system_text

# Packages needed for each provider (only imported when that provider is used)
PROVIDER_PACKAGES = {"gemini": "google.genai", "claude": "anthropic"}


def provider_status():
    """What is set up, for the Settings page and tools - shows if a key is set, NEVER the key."""
    provider = config.AI_PROVIDER
    if provider not in PROVIDER_PACKAGES:
        return {"provider": "off", "ready": False, "reason": "AI is switched off (AI_PROVIDER)."}
    installed = _module_found(PROVIDER_PACKAGES[provider])
    key_set = bool(os.environ.get(config.AI_KEY_NAMES[provider], "").strip())
    reason = None
    if not installed:
        reason = f"Package for {provider} is not installed (pip install -r requirements.txt)."
    elif not key_set:
        reason = f"{config.AI_KEY_NAMES[provider]} is empty in .env."
    return {"provider": provider, "model": config.AI_MODELS[provider], "package_installed": installed,
            "key_set": key_set, "ready": installed and key_set, "reason": reason}


def _module_found(name):
    """True if the package can be imported (without importing it)."""
    try:
        return find_spec(name) is not None
    except ModuleNotFoundError:                         # e.g. "google" itself is missing
        return False


# ---------------- talking to the providers ----------------

def _ask_gemini(system_text, user_text):
    from google import genai
    from google.genai import types
    client = genai.Client(api_key=os.environ[config.AI_KEY_NAMES["gemini"]],
                          http_options=types.HttpOptions(timeout=config.AI_TIMEOUT_SECONDS * 1000))
    response = client.models.generate_content(
        model=config.AI_MODELS["gemini"],
        contents=user_text,
        config=types.GenerateContentConfig(
            system_instruction=system_text,
            response_mime_type="application/json",      # ask for JSON only
            max_output_tokens=1024,
            thinking_config=types.ThinkingConfig(thinking_budget=0),   # short answer, no long reasoning
        ),
    )
    return response.text


def _ask_claude(system_text, user_text):
    import anthropic
    client = anthropic.Anthropic(api_key=os.environ[config.AI_KEY_NAMES["claude"]],
                                 timeout=config.AI_TIMEOUT_SECONDS, max_retries=0)
    response = client.messages.create(
        model=config.AI_MODELS["claude"],
        max_tokens=2048,
        system=system_text,
        output_config={"effort": "low"},                 # short, fast answer
        messages=[{"role": "user", "content": user_text}],
    )
    if response.stop_reason == "refusal":
        return None
    return "".join(block.text for block in response.content if block.type == "text")


ASK = {"gemini": _ask_gemini, "claude": _ask_claude}


def ask_ai(system_text, user_text):
    """Sends text to the chosen provider and returns its answer, or None if anything goes wrong.
    Runs in a helper thread, so even a stuck network call can never hold up the caller
    longer than AI_TIMEOUT_SECONDS (+1 s)."""
    status = provider_status()
    if not status["ready"]:
        return None
    result = {}

    def call():
        try:
            result["text"] = ASK[status["provider"]](system_text, user_text)
        except Exception as error:                      # no internet, wrong key, quota, ...
            # Only the kind of error is noted - never the key or the request
            result["error"] = type(error).__name__

    worker = threading.Thread(target=call, daemon=True)
    worker.start()
    worker.join(config.AI_TIMEOUT_SECONDS + 1)
    if worker.is_alive():
        return None                                     # too slow: give up, use the rule-based advice
    return result.get("text")


# ---------------- what is sent: a WHITELIST of class numbers ----------------
# Only these fields may ever leave the computer. No images, faces, student IDs,
# teacher name, class name or email - check_whitelist() refuses anything else.

ALLOWED_FIELDS = {
    "minute_of_lesson": int,        # e.g. 35
    "lesson_length_min": int,       # planned length, e.g. 60
    "time_of_day": str,             # "14:20"
    "students_detected": int,       # faces now (a count, no identities)
    "engagement_pct": int,          # class engagement now, 0-100
    "low_share_pct": int,           # % of faces with low engagement now
    "low_for_seconds": int,         # how long the low share has been above the threshold
    "trend_last_5_min": str,        # "rising" / "falling" / "steady" / "unknown"
    "top_emotions": dict,           # the 3 most common emotions in %, e.g. {"neutral": 45, "sad": 25}
    "alerts_this_lesson": int,
    "tips_already_tried": list,     # names of tips the teacher already tried (from the tip list)
}
TRENDS = {"rising", "falling", "steady", "unknown"}


def _average(records, key):
    return sum(r[key] for r in records) / len(records) if records else None


def build_lesson_numbers(timeline, session_start, now, alerts, tips_tried=()):
    """Builds the data for the AI from the engine's per-second records - numbers only.
    timeline: per-second records (time, total, engagement_pct, low_share_pct, emotion_counts)
    alerts: the session's alerts (objects with started_at / ended_at)."""
    from core.engagement import EMOTIONS                # emotion names from models/labels.json

    with_faces = [r for r in timeline if r["total"] > 0]
    last_minute = [r for r in with_faces if now - r["time"] <= 60]
    five_minutes_ago = [r for r in with_faces if 240 <= now - r["time"] <= 300]
    latest = with_faces[-1] if with_faces else {"total": 0, "engagement_pct": 0, "low_share_pct": 0}

    # Trend: engagement in the last minute compared with about 5 minutes ago
    trend = "unknown"
    if last_minute and five_minutes_ago:
        change = _average(last_minute, "engagement_pct") - _average(five_minutes_ago, "engagement_pct")
        trend = "rising" if change >= 5 else "falling" if change <= -5 else "steady"

    # The 3 most common emotions in the last minute, as % of all faces
    faces = sum(r["total"] for r in last_minute)
    counts = {e: sum(r.get("emotion_counts", {}).get(e, 0) for r in last_minute) for e in EMOTIONS}
    top = sorted(counts.items(), key=lambda item: -item[1])[:3]
    top_emotions = {e: round(100 * c / faces) for e, c in top if c > 0} if faces else {}

    # How long the low share has been above the threshold (the active alert, if any)
    active = [a for a in alerts if a.ended_at is None]
    low_for = int(now - active[-1].started_at) if active else 0

    return {
        "minute_of_lesson": int((now - session_start) // 60),
        "lesson_length_min": int(config.LESSON_LENGTH_MINUTES),
        "time_of_day": time.strftime("%H:%M", time.localtime(now)),
        "students_detected": int(latest["total"]),
        "engagement_pct": round(latest["engagement_pct"]),
        "low_share_pct": round(latest["low_share_pct"]),
        "low_for_seconds": low_for,
        "trend_last_5_min": trend,
        "top_emotions": top_emotions,
        "alerts_this_lesson": len(alerts),
        "tips_already_tried": [str(t)[:60] for t in list(tips_tried)[:10]],
    }


def check_whitelist(data):
    """True only if data has exactly the allowed fields with the right kinds of values.
    Anything else (a name, an ID, an image, an extra field) -> False -> nothing is sent."""
    from core.engagement import EMOTIONS
    if not isinstance(data, dict) or set(data) != set(ALLOWED_FIELDS):
        return False
    for field, kind in ALLOWED_FIELDS.items():
        value = data[field]
        if kind is int and (not isinstance(value, int) or isinstance(value, bool) or not -1 <= value <= 100000):
            return False
        if kind is str and (not isinstance(value, str) or len(value) > 10):
            return False
        if kind is not int and kind is not str and not isinstance(value, kind):
            return False
    if data["trend_last_5_min"] not in TRENDS:
        return False
    if any(e not in EMOTIONS or not isinstance(p, int) for e, p in data["top_emotions"].items()):
        return False
    if len(data["top_emotions"]) > 3:
        return False
    return all(isinstance(t, str) and len(t) <= 60 for t in data["tips_already_tried"]) \
        and len(data["tips_already_tried"]) <= 10


# ---------------- suggestions ----------------

TIPS = load_tips()                                     # core/tips.json
TIPS_BY_ID = {t["id"]: t for t in TIPS}
SYSTEM_TEXT = suggestions_system_text(TIPS)            # English
MAX_ACTION_WORDS, MAX_WHY_WORDS = 14, 18               # asked for 12 / 15 - a little room before refusing


def in_language(text, lang):
    """Is the AI text written in the teacher's language? Kurdish uses Arabic letters,
    English and Malay use Latin letters. A text in the wrong script is refused (-> rule-based tips)."""
    arabic = sum(1 for c in text if "؀" <= c <= "ۿ")
    latin = sum(1 for c in text if c.isascii() and c.isalpha())
    if not arabic + latin:
        return False
    return arabic > latin if lang == "ckb" else latin > arabic


def parse_suggestions(text, tried=(), lang="en"):
    """Checks the AI answer: valid JSON, exactly 3 different tips FROM THE TIP LIST,
    not already tried, short texts in the teacher's language. Otherwise None (-> standard tips)."""
    try:
        items = json.loads(text)
    except (TypeError, ValueError):
        return None
    if not isinstance(items, list) or len(items) != 3:
        return None
    suggestions = []
    for item in items:
        if not isinstance(item, dict):
            return None
        tip_id = str(item.get("tip_id", ""))
        action, why = str(item.get("action", "")).strip(), str(item.get("why", "")).strip()
        if tip_id not in TIPS_BY_ID or tip_id in tried or tip_id in [s["tip_id"] for s in suggestions]:
            return None
        if not action or not why or len(action.split()) > MAX_ACTION_WORDS or len(why.split()) > MAX_WHY_WORDS:
            return None
        if not in_language(action + " " + why, lang):
            return None                                 # e.g. English answer for a Kurdish teacher
        suggestions.append({"tip_id": tip_id, "action": action, "why": why})
    return suggestions


def get_suggestions(lesson_numbers, tried_ids=(), lang="en"):
    """3 suggestions from the online AI for this moment of the lesson, in the teacher's language
    (en / ckb / ms), or None (then the standard tips are shown, translated). lesson_numbers must pass
    the whitelist (see build_lesson_numbers) - otherwise NOTHING is sent. Only numbers are sent;
    the language is part of the instructions."""
    if not check_whitelist(lesson_numbers):
        return None
    system_text = SYSTEM_TEXT if lang == "en" else suggestions_system_text(TIPS, lang)
    answer = ask_ai(system_text, json.dumps(lesson_numbers, sort_keys=True))
    return parse_suggestions(answer, tried_ids, lang) if answer else None


# ---------------- standard tips (no AI needed) ----------------

def situations(numbers):
    """Which situations from tips.json fit the class numbers now, with a short reason each."""
    emotions = numbers["top_emotions"]
    found = []
    if emotions.get("sad", 0) >= 25:
        found.append(("many_sad", f"{emotions['sad']}% of faces look sad right now."))
    if emotions.get("fear", 0) >= 15:
        found.append(("worried", f"{emotions['fear']}% of faces look worried."))
    if emotions.get("angry", 0) + emotions.get("disgust", 0) >= 15:
        found.append(("frustrated", "Some faces look annoyed or frustrated."))
    if numbers["trend_last_5_min"] == "falling":
        found.append(("falling", "Engagement has been falling for about 5 minutes."))
    if emotions.get("neutral", 0) >= 45:
        found.append(("many_neutral", f"{emotions['neutral']}% of faces look neutral and quiet."))
    if numbers["low_share_pct"] >= 25:
        found.append(("low_engagement", f"{numbers['low_share_pct']}% of the class shows low engagement."))
    if numbers["minute_of_lesson"] >= 30:
        found.append(("long_lesson", f"It is minute {numbers['minute_of_lesson']} of the lesson."))
    if int(numbers["time_of_day"][:2]) >= 13:
        found.append(("afternoon", "Afternoon lessons often need a change of pace."))
    return found


def standard_suggestions(numbers, tried_ids=()):
    """The 3 tips from tips.json that fit the situation best (used when the AI is off or fails)."""
    found = situations(numbers)
    reasons = dict(found)
    order = [name for name, _ in found]                  # earlier situations are more important

    def score(tip):
        matches = [s for s in order if s in tip["fits"]]
        return (len(matches), -min((order.index(s) for s in matches), default=99))

    candidates = [t for t in TIPS if t["id"] not in tried_ids] or TIPS
    best = sorted(candidates, key=score, reverse=True)[:3]
    result, used = [], set()
    for tip in best:
        matches = [s for s in order if s in tip["fits"]]
        # Prefer a reason the other tips did not use yet, so the 3 "why" lines differ
        match = next((s for s in matches if s not in used), matches[0] if matches else None)
        used.add(match)
        why = reasons.get(match, f"Class engagement is {numbers['engagement_pct']}% right now.")
        result.append({"tip_id": tip["id"], "action": tip["action"], "why": why})
    return result


class SuggestionTimer:
    """Do not call the AI every second: call when an alert STARTS, then at most once every
    AI_MIN_SECONDS_BETWEEN_CALLS while that alert is still active. The last answer is kept and reused."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.alert_number = None
        self.last_call = None
        self.last_suggestions = None

    def should_call(self, alert_number, now=None):
        now = time.time() if now is None else now
        if alert_number is None:
            return False                                # no active alert: no call
        if alert_number != self.alert_number:
            return True                                 # a new alert started
        return now - self.last_call >= config.AI_MIN_SECONDS_BETWEEN_CALLS

    def remember(self, alert_number, suggestions, now=None):
        self.alert_number = alert_number
        self.last_call = time.time() if now is None else now
        if suggestions:
            self.last_suggestions = suggestions


# ---------------- the "What can I do?" suggestions during a lesson ----------------

FOLLOW_UP_SECONDS = 180      # engagement is measured again 3 minutes after "I tried this"


def recent_average(timeline, key, seconds=30):
    """Average of a class number over the last `seconds` records that had faces."""
    values = [r[key] for r in timeline[-seconds:] if r["total"] > 0]
    return round(sum(values) / len(values), 1) if values else None


class SuggestionManager:
    """Keeps the 3 suggestions for the current alert and the teacher's feedback on them.
    - When an alert starts: 3 standard tips at once, then the AI is asked in the background;
      its answer replaces them (at most one call every 2 minutes per alert).
    - "I tried this" / "Not useful": saved with the reaction time and the engagement before;
      3 minutes after "I tried this" the engagement is measured again.
    tell(event, data) is the engine's listener, so everything is saved in the database."""

    def __init__(self, tell):
        self.tell = tell
        self.lock = threading.Lock()
        self.lang = "en"                    # the teacher's dashboard language (set when a lesson starts)
        self.reset()

    def reset(self):
        """New lesson: no suggestions, nothing tried."""
        with self.lock:
            self.timer = SuggestionTimer()
            self.current = None             # {"alert_number", "source", "items", "time", "pending"}
            self.feedback = {}              # tip_id -> "tried" / "not_useful" (for the current suggestions)
            self.tried_ids = []             # every tip tried in this lesson (sent to the AI)
            self.follow_ups = []            # "I tried this" waiting for the 3-minute check
            self.alert_fired_at = {}        # alert number -> time the alert was raised

    def update(self, now, timeline, alerts, session_start):
        """Called once per second by the engine (outside its lock)."""
        active = next((a for a in reversed(alerts) if a.ended_at is None), None)
        if active is not None:
            self.alert_fired_at[active.number] = active.fired_at
        self._check_follow_ups(now, timeline)
        alert_number = active.number if active else None
        with self.lock:
            if not self.timer.should_call(alert_number, now):
                return
            new_alert = alert_number != self.timer.alert_number
            self.timer.remember(alert_number, None, now)
            tried = list(self.tried_ids)
        names = [TIPS_BY_ID[t]["action"] for t in tried if t in TIPS_BY_ID]
        numbers = build_lesson_numbers(timeline, session_start, now, alerts, tips_tried=names)
        if new_alert:
            # The card fills at once with standard tips; the AI answer comes a few seconds later
            self._set(alert_number, "standard", standard_suggestions(numbers, tried), now, pending=True)
        threading.Thread(target=self._ask_ai, args=(alert_number, numbers, tried, now, new_alert),
                         daemon=True).start()

    def _ask_ai(self, alert_number, numbers, tried, now, first_call):
        # None if AI off / slow / wrong answer (the language is passed only when it is not English)
        language = {"lang": self.lang} if self.lang != "en" else {}
        suggestions = get_suggestions(numbers, tried, **language)
        with self.lock:
            if not self.current or self.current["alert_number"] != alert_number:
                return                                           # a newer alert took over
            self.current["pending"] = False
        if suggestions:
            self._set(alert_number, "ai", suggestions, now, pending=False)
        elif first_call:
            self.tell("suggestions", self._saved_form())         # save the standard tips once

    def _set(self, alert_number, source, items, now, pending):
        with self.lock:
            changed = not self.current or self.current["alert_number"] != alert_number
            if changed:
                self.feedback = {}
            self.current = {"alert_number": alert_number, "source": source, "items": items,
                            "time": now, "pending": pending}
        if not pending:
            self.tell("suggestions", self._saved_form())

    def _saved_form(self):
        with self.lock:
            return {"alert_number": self.current["alert_number"], "time": self.current["time"],
                    "source": self.current["source"], "items": list(self.current["items"])}

    def record_feedback(self, tip_id, verdict, now, timeline):
        """The teacher clicked "I tried this" or "Not useful". Returns False if the tip is not shown now."""
        with self.lock:
            if not self.current or tip_id not in [i["tip_id"] for i in self.current["items"]] \
                    or verdict not in ("tried", "not_useful") or tip_id in self.feedback:
                return False
            self.feedback[tip_id] = verdict
            alert_number, source = self.current["alert_number"], self.current["source"]
            if verdict == "tried" and tip_id not in self.tried_ids:
                self.tried_ids.append(tip_id)
        fired = self.alert_fired_at.get(alert_number)
        entry = {"alert_number": alert_number, "tip_id": tip_id, "verdict": verdict, "time": now,
                 "source": source,
                 "reaction_seconds": round(now - fired, 1) if fired else None,
                 "engagement_before": recent_average(timeline, "engagement_pct"),
                 "low_share_before": recent_average(timeline, "low_share_pct")}
        self.tell("tip_feedback", entry)
        if verdict == "tried":
            with self.lock:
                self.follow_ups.append(entry)
        return True

    def record_coach_tip(self, tip_id, now, timeline):
        """'I'll try it' on a Coach message whose tip is not on the alert card (e.g. a class check).
        Saved like 'I tried this' (alert number 0, source 'coach'), with the same 3-minute check."""
        with self.lock:
            if tip_id not in TIPS_BY_ID or tip_id in self.tried_ids:
                return False
            self.tried_ids.append(tip_id)
        entry = {"alert_number": 0, "tip_id": tip_id, "verdict": "tried", "time": now, "source": "coach",
                 "reaction_seconds": None,
                 "engagement_before": recent_average(timeline, "engagement_pct"),
                 "low_share_before": recent_average(timeline, "low_share_pct")}
        self.tell("tip_feedback", entry)
        with self.lock:
            self.follow_ups.append(entry)
        return True

    def _check_follow_ups(self, now, timeline):
        """3 minutes after "I tried this": did the class recover?"""
        with self.lock:
            due = [f for f in self.follow_ups if now - f["time"] >= FOLLOW_UP_SECONDS]
            self.follow_ups = [f for f in self.follow_ups if f not in due]
        for entry in due:
            self.tell("tip_result", {"time": entry["time"], "tip_id": entry["tip_id"],
                                     "engagement_after": recent_average(timeline, "engagement_pct"),
                                     "low_share_after": recent_average(timeline, "low_share_pct")})

    def snapshot(self):
        """For the dashboard (Live Monitor alert message + Alerts page card)."""
        with self.lock:
            if not self.current:
                return None
            return {**self.current, "items": list(self.current["items"]), "feedback": dict(self.feedback)}
