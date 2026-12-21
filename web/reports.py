# ============================================================
# SMART CLASSROOM - Weekly report (Settings & Help page, small card)
# How each class did this week, from the lesson summaries (numbers only).
# A teacher sees only their own classes; the administrator (head of department) sees all.
# ============================================================

import json
from collections import defaultdict
from datetime import date, datetime, timedelta

import config
from core.engagement import EMOTIONS
from core.lesson_summary import WEEKLY_SENTENCES, build_week_numbers
from web import capture_reports
from database import db
from web.feedback import PROBLEM_TEXT
from web.i18n import translate

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
LONG_DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def week_start(week_text=None):
    """'2026-W43' -> Monday of that week (date). No text = this week."""
    if week_text:
        try:
            year, week = week_text.split("-W")
            return date.fromisocalendar(int(year), int(week), 1)
        except (ValueError, TypeError):
            pass
    today = date.today()
    return today - timedelta(days=today.weekday())


def week_text(monday):
    year, week, _ = monday.isocalendar()
    return f"{year}-W{week:02d}"


def timestamp(day):
    return datetime(day.year, day.month, day.day).timestamp()


def weighted_average(pairs):
    """pairs = [(value, weight)]: average where longer lessons count more.
    Only very short lessons (all 0 minutes long): every lesson counts the same (before: None -> the weekly
    report crashed with a 500 error). No lessons at all: None."""
    pairs = [(v, w) for v, w in pairs if v is not None]
    if not pairs:
        return None
    total_weight = sum(w for _, w in pairs)
    if not total_weight:
        return sum(v for v, _ in pairs) / len(pairs)
    return sum(v * w for v, w in pairs) / total_weight


def class_key(lesson):
    return (lesson["teacher_id"], lesson["class_id"])


def kind_sentence(lessons, average, change):
    """One short, supportive sentence about the class (support, not blame)."""
    if not lessons:
        return "No lessons were recorded this week."
    lowest = min(lessons, key=lambda l: l["avg_engagement"])
    when = datetime.fromtimestamp(lowest["started_at"])
    part = "morning" if when.hour < 12 else "afternoon"
    if len(lessons) > 1 and lowest["avg_engagement"] < average - 8:
        return (f"Engagement was lower on {LONG_DAY_NAMES[when.weekday()]} {part} "
                f"({round(lowest['avg_engagement'])}%) than the week's average ({round(average)}%).")
    if change is not None and change >= 5:
        return "Engagement went up compared with last week - what worked can be repeated."
    if change is not None and change <= -5:
        return "Engagement was a little lower than last week; a short check-in with the class may help."
    return "Engagement was steady this week."


def weekly_report(week=None, teacher_id=None, lang="en"):
    """teacher_id: only that teacher's classes (None = all classes, for the administrator).
    lang: the viewer's language, for the AI sentence (the code sentence is translated on the page)."""
    monday = week_start(week)
    start, end = timestamp(monday), timestamp(monday + timedelta(days=7))
    lessons = db.summaries_between(start, end, teacher_id)
    previous = db.summaries_between(timestamp(monday - timedelta(days=7)), start, teacher_id)
    feedback = db.list_feedback(teacher_id, limit=200, start=start, end=end)
    # Engagement per activity (Lecture / Group work / Quiz / Video), from the per-minute numbers
    activity_minutes = defaultdict(lambda: defaultdict(list))
    for row in db.activity_minutes_between(start, end, teacher_id):
        activity_minutes[(row["teacher_id"], row["class_id"])][row["activity"] or "lecture"].append(row["engagement_pct"])

    by_class, previous_by_class = defaultdict(list), defaultdict(list)
    for lesson in lessons:
        by_class[class_key(lesson)].append(lesson)
    for lesson in previous:
        previous_by_class[class_key(lesson)].append(lesson)

    rows = []
    for key, class_lessons in by_class.items():
        first = class_lessons[0]
        minutes = sum(l["duration_minutes"] for l in class_lessons)
        average = weighted_average([(l["avg_engagement"], l["duration_minutes"]) for l in class_lessons])
        before = weighted_average([(l["avg_engagement"], l["duration_minutes"]) for l in previous_by_class[key]])
        change = round(average - before, 1) if before is not None else None

        emotions = {e: 0.0 for e in EMOTIONS}
        for lesson in class_lessons:
            for emotion, value in json.loads(lesson["emotion_totals"]).items():
                emotions[emotion] = emotions.get(emotion, 0) + value
        emotion_sum = sum(emotions.values()) or 1
        most_common = max(emotions, key=emotions.get) if sum(emotions.values()) else None

        weight = [(l, l["duration_minutes"] * max(l["avg_students"], 1)) for l in class_lessons]
        levels = {level: round(weighted_average([(l[f"{level}_pct"], w) for l, w in weight]), 1)
                  for level in ("high", "medium", "low")}

        days = defaultdict(list)
        for lesson in class_lessons:
            days[datetime.fromtimestamp(lesson["started_at"]).weekday()].append(
                (lesson["avg_engagement"], lesson["duration_minutes"]))
        by_day = [{"day": DAY_NAMES[d], "engagement": round(weighted_average(days[d]), 1) if days[d] else None}
                  for d in range(5)]

        teacher_feedback = [{"date": datetime.fromtimestamp(f["created_at"]).strftime("%a %d %b"),
                             "problems": [PROBLEM_TEXT.get(p, p) for p in json.loads(f["problems"])],
                             "status": f["status"]}
                            for f in feedback if f["teacher_id"] == first["teacher_id"]]

        # One kind sentence: written by the online AI if it is set up (numbers only), else made in code
        # (critical emotion capture on: alerts rejected by the lecturer do not count)
        alerts = sum(capture_reports.counted_alerts(l["session_id"], l["alerts_count"]) for l in class_lessons)
        numbers = build_week_numbers(class_lessons, average, change, alerts, most_common)
        ai_sentence = WEEKLY_SENTENCES.sentence(db, week_text(monday), key[0], key[1], numbers, lang)

        rows.append({
            "teacher": first["teacher_name"] or "Unknown teacher",
            "class": f"{first['course_code']} · {first['course_name']}" if first["course_code"] else "No class",
            "lessons": len(class_lessons),
            "minutes": round(minutes),
            "avg_engagement": round(average, 1),
            "change": change,
            "alerts": alerts,
            "most_common_emotion": most_common,
            "emotions": {e: round(100 * emotions[e] / emotion_sum, 1) for e in EMOTIONS},
            "levels": levels,
            "by_day": by_day,
            "feedback": teacher_feedback,
            "sentence": ai_sentence or kind_sentence(class_lessons, average, change),
            "sentence_source": "ai" if ai_sentence else "code",
            "by_activity": [{"activity": config.ACTIVITIES.get(a, a), "minutes": len(v),
                             "engagement": round(sum(v) / len(v), 1)}
                            for a, v in activity_minutes[key].items()],
        })
        if capture_reports.on():           # only the cases the lecturer confirmed ("Yes, correct")
            box = capture_reports.review_box(lesson_ids=[l["session_id"] for l in class_lessons])
            rows[-1]["accepted_cases"] = box["overall"]["accepted"]
            # the head of department's per-class consent ("Capture allowed")
            rows[-1]["capture_allowed"] = db.class_capture_allowed(key[1])
    rows.sort(key=lambda r: (r["teacher"], r["class"]))
    report = {
        "week": week_text(monday),
        "label": f"{monday:%d %b} - {monday + timedelta(days=6):%d %b %Y}",
        "rows": rows,
        "emotions": EMOTIONS,
    }
    if capture_reports.on():               # critical emotion capture: the review numbers of the week
        report["capture"] = capture_reports.review_box(lesson_ids=[l["session_id"] for l in lessons])
    return report


CSV_HEADER = ["Teacher", "Class", "Lessons", "Total minutes", "Avg engagement %", "Change vs last week",
              "Low-engagement alerts", "Most common emotion", "Summary"]


def weekly_csv(report, lang="en"):
    """The report as CSV text (opens in Excel), with the header and texts in the teacher's language.
    Kurdish / Malay files start with a UTF-8 mark (BOM), so Excel shows the Kurdish letters correctly."""
    capture = report.get("capture") is not None          # critical emotion capture on: one more column
    header = CSV_HEADER + (["Accepted cases"] if capture else [])
    lines = [",".join(translate(h, lang) for h in header)]
    for r in report["rows"]:
        change = "" if r["change"] is None else f"{r['change']:+}"
        emotion = translate((r["most_common_emotion"] or "").capitalize(), lang)
        cells = [translate(r["teacher"], lang), translate(r["class"], lang), r["lessons"], r["minutes"],
                 r["avg_engagement"], change, r["alerts"], emotion, translate(r["sentence"], lang)]
        if capture:                                               # a number - never a photo
            cells.append(r.get("accepted_cases", 0) if r.get("capture_allowed", True)
                         else translate("not allowed", lang))
        lines.append(",".join('"' + str(c).replace('"', '""') + '"' for c in cells))
    return ("﻿" if lang != "en" else "") + "\n".join(lines) + "\n"
