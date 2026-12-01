# ============================================================
# SMART CLASSROOM - Lesson summary (after Stop) and weekly sentence
#
#   saved lesson NUMBERS -> online AI (Gemini / Claude) -> 2-3 sentences + 1 idea
#                        -> no AI / no internet / bad answer -> the same made in code
#
# - Only numbers (and tip names from core/tips.json) are sent: never images, faces,
#   names, student IDs, the teacher's name or the class name. A whitelist checks this.
# - Works without google-genai / anthropic installed: then the code version is used.
# - Switches in config.py: LESSON_SUMMARY, AI_LESSON_SUMMARY, AI_WEEKLY_SENTENCE.
# ============================================================

import json
import threading
import time
from datetime import datetime

import config
from core import ai_assistant
from core.ai_prompts import summary_system_text, weekly_system_text
from core.engagement import EMOTIONS

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
PARTS_OF_DAY = {"morning", "afternoon", "evening"}
TIP_RESULTS = {"helped", "no change", "unknown"}
MAX_SUMMARY_WORDS, MAX_IDEA_WORDS, MAX_SENTENCE_WORDS = 75, 25, 35    # asked for less - a little room


def part_of_day(timestamp):
    hour = datetime.fromtimestamp(timestamp).hour
    return "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"


def _average(values):
    return sum(values) / len(values) if values else 0


# ---------------- 1. the numbers of one lesson (whitelist) ----------------

SUMMARY_FIELDS = {
    "lesson_minutes": int,           # how long the lesson was
    "part_of_day": str,              # "morning" / "afternoon" / "evening"
    "avg_students": int,             # faces on average (a count, no identities)
    "avg_engagement_pct": int,       # whole lesson
    "start_engagement_pct": int,     # first 10 minutes
    "end_engagement_pct": int,       # last 10 minutes
    "lowest_minute": int,            # minute of the lesson with the lowest engagement
    "lowest_engagement_pct": int,
    "alerts": int,                   # low-engagement alerts in this lesson
    "longest_low_seconds": int,      # longest alert
    "top_emotions": dict,            # 3 most common emotions in % of faces, e.g. {"neutral": 45}
    "tips_tried": list,              # [{"tip": "...", "result": "helped" / "no change" / "unknown"}]
}


def tip_result(row):
    """Did engagement go up in the 3 minutes after "I tried this"?"""
    if row["engagement_before"] is None or row["engagement_after"] is None:
        return "unknown"
    return "helped" if row["engagement_after"] - row["engagement_before"] >= 5 else "no change"


def build_summary_numbers(summary, minutes, tip_rows):
    """summary: the session_summary row, minutes: its session_minutes rows,
    tip_rows: its tip_feedback rows. Returns numbers only (checked by check_summary_numbers)."""
    with_faces = [m for m in minutes if m["students_detected"] > 0] or list(minutes)
    engagement = [m["engagement_pct"] for m in with_faces]
    window = min(10, max(1, len(engagement) // 3))          # first / last 10 minutes (less in a short lesson)
    lowest = min(range(len(with_faces)), key=lambda i: engagement[i]) if with_faces else None
    start_time = summary["started_at"]

    totals = json.loads(summary["emotion_totals"]) if summary["emotion_totals"] else {}
    total = sum(totals.values())
    top = sorted(((e, totals.get(e, 0)) for e in EMOTIONS), key=lambda item: -item[1])[:3]

    tried = [row for row in tip_rows if row["verdict"] == "tried"]
    tips = []
    for row in tried[:5]:
        tip = ai_assistant.TIPS_BY_ID.get(row["tip_id"])
        if tip:
            tips.append({"tip": tip["action"][:60], "result": tip_result(row)})

    return {
        "lesson_minutes": int(round(summary["duration_minutes"])),
        "part_of_day": part_of_day(start_time),
        "avg_students": int(round(summary["avg_students"])),
        "avg_engagement_pct": int(round(summary["avg_engagement"])),
        "start_engagement_pct": int(round(_average(engagement[:window]))),
        "end_engagement_pct": int(round(_average(engagement[-window:]))),
        "lowest_minute": int((with_faces[lowest]["time"] - start_time) // 60) if lowest is not None else 0,
        "lowest_engagement_pct": int(round(engagement[lowest])) if lowest is not None else 0,
        "alerts": int(summary["alerts_count"]),
        "longest_low_seconds": int(round(summary["longest_low_period"])),
        "top_emotions": {e: round(100 * c / total) for e, c in top if c > 0} if total else {},
        "tips_tried": tips,
    }


def _numbers_ok(data, fields):
    """Exactly these fields, whole numbers 0-100000 or short texts - anything else is refused."""
    if not isinstance(data, dict) or set(data) != set(fields):
        return False
    for field, kind in fields.items():
        value = data[field]
        if kind is int and (not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 100000):
            return False
        if kind is str and (not isinstance(value, str) or len(value) > 12):
            return False
        if kind in (dict, list) and not isinstance(value, kind):
            return False
    return True


def check_summary_numbers(data):
    if not _numbers_ok(data, SUMMARY_FIELDS) or data["part_of_day"] not in PARTS_OF_DAY:
        return False
    emotions = data["top_emotions"]
    if len(emotions) > 3 or any(e not in EMOTIONS or not isinstance(p, int) for e, p in emotions.items()):
        return False
    tip_names = {t["action"][:60] for t in ai_assistant.TIPS}
    return len(data["tips_tried"]) <= 5 and all(
        isinstance(t, dict) and set(t) == {"tip", "result"} and t["tip"] in tip_names and t["result"] in TIP_RESULTS
        for t in data["tips_tried"])


# ---------------- 2. the summary made in code (no AI needed) ----------------

def code_summary(n):
    """2-3 short sentences + 1 idea for the next lesson, from the numbers only."""
    length = f"{n['lesson_minutes']}-minute" if n["lesson_minutes"] >= 1 else "short"
    sentences = [f"This {length} {n['part_of_day']} lesson had an average "
                 f"engagement of {n['avg_engagement_pct']}%."]
    change = n["end_engagement_pct"] - n["start_engagement_pct"]
    if n["alerts"]:
        alerts = "1 low-engagement alert" if n["alerts"] == 1 else f"{n['alerts']} low-engagement alerts"
        sentences.append(f"Engagement was lowest around minute {n['lowest_minute']} "
                         f"({n['lowest_engagement_pct']}%), and there {'was' if n['alerts'] == 1 else 'were'} {alerts}.")
    elif change <= -8:
        sentences.append(f"It started at {n['start_engagement_pct']}% and ended at {n['end_engagement_pct']}%, "
                         "so attention dropped towards the end.")
    elif change >= 8:
        sentences.append(f"It rose from {n['start_engagement_pct']}% to {n['end_engagement_pct']}% "
                         "during the lesson.")
    else:
        sentences.append("Engagement stayed fairly steady, with no alerts.")

    helped = [t["tip"] for t in n["tips_tried"] if t["result"] == "helped"]
    no_change = [t["tip"] for t in n["tips_tried"] if t["result"] == "no change"]
    if helped:
        sentences.append(f"\"{helped[0]}\" helped: engagement went up after you tried it.")
    elif no_change:
        sentences.append(f"You tried \"{no_change[0]}\"; it did not change much this time.")

    emotions = n["top_emotions"]
    if helped:
        idea = f"Try \"{helped[0]}\" again, a little before minute {max(5, n['lowest_minute'] - 5)}."
    elif n["alerts"] or change <= -8:
        idea = f"Plan a short activity or 2-minute break around minute {max(5, n['lowest_minute'] - 5)}."
    elif emotions.get("sad", 0) >= 25:
        idea = "Start with a short, easy success (a quick question everyone can answer)."
    elif n["avg_engagement_pct"] >= 65:
        idea = "Keep the same lesson structure - it worked well."
    else:
        idea = "Add one quick question to the class every 10 minutes."
    return {"summary": " ".join(sentences), "idea": idea}


# ---------------- 3. the AI version (checked, else None) ----------------

def _short_text(value, max_words):
    text = str(value or "").strip()
    return text if text and len(text.split()) <= max_words and len(text) <= 600 else None


def parse_summary(text, lang="en"):
    """The AI must answer {"summary": "...", "idea": "..."} with short texts in the teacher's
    language - else None (then the code version is kept, translated on the page)."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    summary, idea = _short_text(data.get("summary"), MAX_SUMMARY_WORDS), _short_text(data.get("idea"), MAX_IDEA_WORDS)
    if not (summary and idea) or not ai_assistant.in_language(summary + " " + idea, lang):
        return None
    return {"summary": summary, "idea": idea}


def ai_summary(numbers, lang="en"):
    """Summary from the online AI in the teacher's language, or None (AI off, no package/key/internet,
    slow or bad answer). Only numbers are sent; the language is part of the instructions."""
    if not config.AI_LESSON_SUMMARY or not check_summary_numbers(numbers):
        return None
    answer = ai_assistant.ask_ai(summary_system_text(lang), json.dumps(numbers, sort_keys=True))
    return parse_summary(answer, lang) if answer else None


def teacher_language(session_id, db):
    """The dashboard language of the teacher of this lesson (en / ckb / ms), English if none is saved."""
    session = db.get_session(session_id)
    teacher = db.get_user(session["teacher_id"]) if session is not None and session["teacher_id"] else None
    saved = teacher["language"] if teacher is not None and "language" in teacher.keys() else None
    return saved if saved in ("en", "ckb", "ms") else "en"


def make_summary(session_id, db, use_ai=True, lang=None):
    """Builds and saves the summary of a finished lesson: the code version at once (English, translated
    on the page), then (if the AI is set up) the AI version in the teacher's language replaces it.
    Returns what was saved last."""
    summary = db.get_summary(session_id)
    if summary is None:
        return None
    numbers = build_summary_numbers(summary, db.get_minutes(session_id), db.get_tip_feedback(session_id))
    result = {"source": "code", **code_summary(numbers)}
    db.save_lesson_summary(session_id, result["source"], result["summary"], result["idea"])
    if use_ai and ai_assistant.provider_status()["ready"]:
        written = ai_summary(numbers, lang or teacher_language(session_id, db))
        if written:
            result = {"source": "ai", **written}
            db.save_lesson_summary(session_id, "ai", written["summary"], written["idea"])
    return result


def summarise_after_stop(session_id, db):
    """Called by the SessionSaver when the teacher presses Stop. The code version is saved
    straight away; the AI is asked in the background so Stop never waits."""
    if not config.LESSON_SUMMARY:
        return
    make_summary(session_id, db, use_ai=False)
    if config.AI_LESSON_SUMMARY and ai_assistant.provider_status()["ready"]:
        threading.Thread(target=make_summary, args=(session_id, db), daemon=True).start()


# ---------------- 4. weekly report: one kind sentence per class ----------------

WEEK_FIELDS = {
    "lessons": int,
    "avg_engagement_pct": int,
    "change_vs_last_week": int,      # percentage points, -100..100 (0 when there was no lesson last week)
    "had_last_week": str,            # "yes" / "no"
    "lowest_day": str,               # weekday of the lowest lesson, e.g. "Thursday"
    "lowest_part": str,              # "morning" / "afternoon" / "evening"
    "lowest_engagement_pct": int,
    "alerts": int,
    "most_common_emotion": str,
}


def build_week_numbers(lessons, average, change, alerts, most_common):
    lowest = min(lessons, key=lambda l: l["avg_engagement"])
    return {
        "lessons": len(lessons),
        "avg_engagement_pct": int(round(average)),
        "change_vs_last_week": int(round(change)) if change is not None else 0,
        "had_last_week": "yes" if change is not None else "no",
        "lowest_day": DAYS[datetime.fromtimestamp(lowest["started_at"]).weekday()],
        "lowest_part": part_of_day(lowest["started_at"]),
        "lowest_engagement_pct": int(round(lowest["avg_engagement"])),
        "alerts": int(alerts),
        "most_common_emotion": most_common or "none",
    }


def check_week_numbers(data):
    if not isinstance(data, dict) or not isinstance(data.get("change_vs_last_week"), int):
        return False
    shifted = {**data, "change_vs_last_week": data["change_vs_last_week"] + 100}    # -100..100 -> 0..200
    return (_numbers_ok(shifted, WEEK_FIELDS) and shifted["change_vs_last_week"] <= 200
            and data["had_last_week"] in ("yes", "no") and data["lowest_day"] in DAYS
            and data["lowest_part"] in PARTS_OF_DAY and data["most_common_emotion"] in (*EMOTIONS, "none"))


def parse_sentence(text, lang="en"):
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    sentence = _short_text(data.get("sentence"), MAX_SENTENCE_WORDS) if isinstance(data, dict) else None
    return sentence if sentence and ai_assistant.in_language(sentence, lang) else None


class WeeklySentences:
    """AI sentences for the weekly report, kept in the database so the AI is asked only once per
    class, week and language (and again only when new lessons change the numbers). The page never waits:
    the first time it shows the code sentence and the AI answer is fetched in the background."""

    def __init__(self):
        self.asking = set()
        self.lock = threading.Lock()

    def sentence(self, db, week, teacher_id, class_id, numbers, lang="en"):
        """Saved AI sentence for these exact numbers in this language, or None (then the code sentence is shown)."""
        if not config.AI_WEEKLY_SENTENCE or not check_week_numbers(numbers):
            return None
        signature = json.dumps(numbers, sort_keys=True)              # what is sent: numbers only
        stored = signature if lang == "en" else f"{signature}|{lang}"  # saved with the language
        saved = db.get_weekly_sentence(week, teacher_id or 0, class_id or 0)
        if saved and saved["numbers"] == stored:
            return saved["sentence"]
        if not ai_assistant.provider_status()["ready"]:
            return None
        key = (week, teacher_id, class_id, signature, lang)
        with self.lock:
            if key in self.asking:
                return None
            self.asking.add(key)
        threading.Thread(target=self._ask, args=(db, key, numbers), daemon=True).start()
        return None

    def _ask(self, db, key, numbers):
        week, teacher_id, class_id, signature, lang = key
        stored = signature if lang == "en" else f"{signature}|{lang}"
        try:
            answer = ai_assistant.ask_ai(weekly_system_text(lang), signature)
            sentence = parse_sentence(answer, lang) if answer else None
            if sentence:
                db.save_weekly_sentence(week, teacher_id or 0, class_id or 0, stored, sentence, time.time())
        finally:
            with self.lock:
                self.asking.discard(key)


WEEKLY_SENTENCES = WeeklySentences()
