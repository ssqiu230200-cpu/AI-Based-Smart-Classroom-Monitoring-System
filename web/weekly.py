# ============================================================
# SMART CLASSROOM - weekly reports (2026-11-23)
#
#   my_weekly(teacher_id, week)   teacher: "My weekly summary" (only their own classes)
#                                 engagement trend per day, weakest moments, most helpful AI Coach tips,
#                                 accepted cases
#   department_weekly(week)       head of department: "Department weekly report" (all classes)
#                                 per class: lessons, average engagement, trend vs last week,
#                                 negative-emotion moments, accepted cases. Sorted by class name - NO ranking.
#
# Both are made automatically from the saved lesson numbers (teachers do not send anything).
# Numbers only - never a photo or a student. Engagement and emotions are always "estimated".
# Built only when the page is opened, so the live system is not slowed down.
# ============================================================

from datetime import date, datetime, timedelta, timezone

from database import db
from web.lesson_report import (TIP_TEXTS, _capture_counts, _minutes_of, _weighted, class_text,
                               finished_lessons, negative_moments)

DAY_KEYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
WEAKEST_SHOWN = 3
# The week is Monday 00:00 -> next Monday 00:00 in Asia/Baghdad time (UTC+3, Iraq has no summer time),
# whatever time zone the computer is set to. The current week includes today's lessons.
BAGHDAD = timezone(timedelta(hours=3), "Asia/Baghdad")


def _ts(day):
    """Midnight at the start of this day in Baghdad -> seconds (the lessons are saved as seconds)."""
    return datetime(day.year, day.month, day.day, tzinfo=BAGHDAD).timestamp()


def _local(moment):
    return datetime.fromtimestamp(moment, BAGHDAD)


def _iso(day):
    year, number, _ = day.isocalendar()
    return f"{year}-W{number:02d}"


def week_monday(text=None, today=None):
    """The Monday of the chosen ISO week ("2026-W48"), else of this week in Baghdad."""
    if text:
        try:
            year, week = text.split("-W")
            return date.fromisocalendar(int(year), int(week), 1)
        except (ValueError, TypeError):
            pass
    today = today or datetime.now(BAGHDAD).date()
    return today - timedelta(days=today.weekday())


def week_info(week=None):
    """The week's Monday and the texts for the page (label, previous / next week)."""
    monday = week_monday(week)
    return monday, {"week": _iso(monday), "label": f"{monday:%d %b} - {monday + timedelta(days=6):%d %b %Y}",
                    "previous": _iso(monday - timedelta(days=7)), "next": _iso(monday + timedelta(days=7)),
                    "start": _ts(monday), "end": _ts(monday + timedelta(days=7))}


def _lessons(teacher_id, monday):
    """This week's and last week's finished lessons - the SAME lessons the Records page lists for those dates.
    (Lessons in which no face was counted are counted as lessons, but left out of the engagement averages.)"""
    this_week = finished_lessons(teacher_id, _ts(monday), _ts(monday + timedelta(days=7)))
    last_week = finished_lessons(teacher_id, _ts(monday - timedelta(days=7)), _ts(monday))
    return this_week, last_week


def _with_faces(lessons):
    return [l for l in lessons if l["avg_students"] > 0]


def _by_class(lessons):
    found = {}
    for l in lessons:
        found.setdefault(l["class_id"], []).append(l)
    return found


def _class_rows(this_week, last_week):
    """One row per class: lessons, average engagement (estimated), trend vs last week, negative moments,
    accepted cases. Sorted by class name (no ranking)."""
    before = _by_class(last_week)
    ids = [l["id"] for l in this_week]
    captures, minutes = _capture_counts(ids), _minutes_of(ids)
    rows = []
    for class_id, lessons in _by_class(this_week).items():
        average = _weighted(_with_faces(lessons))
        previous = _weighted(_with_faces(before.get(class_id, [])))
        rows.append({"class": class_text(lessons[0]), "lessons": len(lessons),
                     "engagement": round(average, 1) if average is not None else None,
                     "trend": round(average - previous, 1) if average is not None and previous is not None else None,
                     "negative_moments": sum(len(negative_moments(minutes.get(l["id"], []))) for l in lessons),
                     "accepted": sum(captures.get(l["id"], (0, 0))[1] for l in lessons)})
    rows.sort(key=lambda r: r["class"])
    return rows


def _by_day(lessons, monday):
    """Average engagement per weekday (None = no lesson that day)."""
    rows = []
    for offset, key in enumerate(DAY_KEYS):
        day = monday + timedelta(days=offset)
        found = [l for l in _with_faces(lessons) if _local(l["started_at"]).date() == day]
        average = _weighted(found)
        rows.append({"day": key, "date": f"{day:%d %b}", "engagement": round(average, 1) if average is not None else None})
    return rows


def _weakest(lessons, minutes):
    """The WEAKEST_SHOWN minutes with the lowest estimated engagement (only minutes with faces)."""
    names = {l["id"]: class_text(l) for l in lessons}
    found = [(m["engagement_pct"], m["time"], session_id) for session_id, rows in minutes.items()
             for m in rows if m["students_detected"] > 0]
    found.sort()
    return [{"date": f"{_local(t):%a %d %b}", "day": DAY_KEYS[_local(t).weekday()],
             "time": f"{_local(t):%H:%M}", "class": names.get(s, ""), "engagement": round(e, 1),
             "session_id": s}
            for e, t, s in found[:WEAKEST_SHOWN]]


def _helpful_tips(session_ids, limit=5):
    """The AI Coach tips of the week with 👍 / 👎 and the average engagement change after ("after", not "because")."""
    if not session_ids:
        return []
    marks = ",".join("?" * len(session_ids))
    with db.connect() as connection:
        rows = connection.execute(
            "SELECT tip_id, SUM(answer = 'useful') AS useful, SUM(answer = 'not_useful') AS not_useful, "
            "AVG(engagement_after - engagement_before) AS change FROM coach_tip_feedback "
            f"WHERE session_id IN ({marks}) GROUP BY tip_id", list(session_ids)).fetchall()
    tips = [{"tip_id": r["tip_id"], "text": TIP_TEXTS.get(r["tip_id"], r["tip_id"]), "useful": r["useful"],
             "not_useful": r["not_useful"], "change": round(r["change"], 1) if r["change"] is not None else None}
            for r in rows]
    tips.sort(key=lambda t: (-(t["useful"] - t["not_useful"]), -(t["change"] or 0)))
    return tips[:limit]


def my_weekly(teacher_id, week=None):
    """Teacher: "My weekly summary" - only this teacher's own classes."""
    monday, info = week_info(week)
    this_week, last_week = _lessons(teacher_id, monday)
    ids = [l["id"] for l in this_week]
    minutes = _minutes_of(ids)
    average, previous = _weighted(_with_faces(this_week)), _weighted(_with_faces(last_week))
    return {**info, "lessons": len(this_week),
            "engagement": round(average, 1) if average is not None else None,
            "trend": round(average - previous, 1) if average is not None and previous is not None else None,
            "by_day": _by_day(this_week, monday), "classes": _class_rows(this_week, last_week),
            "weakest": _weakest(this_week, minutes), "tips": _helpful_tips(ids),
            "accepted": sum(a for _, a in _capture_counts(ids).values())}


def department_weekly(week=None):
    """Head of department: "Department weekly report" - all classes, made from the teachers' lessons."""
    monday, info = week_info(week)
    this_week, last_week = _lessons(None, monday)
    return {**info, "lessons": len(this_week), "rows": _class_rows(this_week, last_week)}
