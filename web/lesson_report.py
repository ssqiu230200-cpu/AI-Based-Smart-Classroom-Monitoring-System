# ============================================================
# SMART CLASSROOM - Records page + AI Teaching Assistant lesson report (Part 1 D/E/F)
#
#   lesson_rows()      the Records table: one row per lesson (numbers only), with filters
#   records_csv()      the same rows as CSV (numbers only - never a photo or a student)
#   build_report()     the report of ONE lesson: timeline, heatmap, strongest / weakest minutes,
#                      emotion mix, negative-emotion moments, Coach suggestion effect,
#                      comparison with the previous lesson, patterns, 3 tips, quick answers
#   weekly_overview()  head of department: per class average, trend and number of lessons
#
# Everything is made by simple rules from the saved class numbers (offline, no AI). It runs only
# when a page is opened - never during the lesson, so the live system is not slowed down.
# Wording rules: emotions and engagement are always "estimated"; after a teacher action we
# write "after", never "because" (the numbers cannot prove a cause).
# Privacy: a teacher sees only their own lessons; captures are counted, their photos never read here.
# ============================================================

import json
from collections import Counter
from datetime import date, datetime, timedelta, timezone

import config
from core.ai_assistant import TIPS_BY_ID
from core.ai_coach import TIPS as COACH_TIPS

TIP_TEXTS = {tip_id: text for tip_id, (_, text) in COACH_TIPS.items()}
from core.engagement import EMOTIONS
from web import capture_store
from database import db

NEGATIVE = ("sad", "angry", "fear", "disgust")
THIRDS = ("start", "middle", "end")


# ---------------- small helpers ----------------

def clock(moment, fmt="%H:%M"):
    return datetime.fromtimestamp(moment).strftime(fmt) if moment else ""


def utc_to_timestamp(text):
    """'2026-11-05T09:14:03Z' (capture times) -> seconds."""
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


def shares(emotions):
    """{emotion: count} -> {emotion: % of the emotion reads} (empty when nothing was read)."""
    total = sum(emotions.values())
    return {e: 100 * emotions.get(e, 0) / total for e in EMOTIONS} if total else {}


def negative_pct(emotions):
    mix = shares(emotions)
    return sum(mix.get(e, 0) for e in NEGATIVE) if mix else 0.0


def main_emotion(emotions):
    return max(emotions, key=emotions.get) if emotions and sum(emotions.values()) else None


def minute_level(minute):
    """The engagement level of most faces in this minute: 'high' / 'medium' / 'low' (None = no faces)."""
    counts = {"high": minute["high_count"], "medium": minute["medium_count"], "low": minute["low_count"]}
    return max(counts, key=counts.get) if sum(counts.values()) else None


def negative_moments(minutes):
    """Runs of minutes with >= NEGATIVE_MOMENT_PCT sad/angry/fear/disgust (estimated) -> one moment each."""
    moments, current = [], None
    for m in minutes:
        emotions = json.loads(m["emotions"])
        pct = negative_pct(emotions) if m["students_detected"] else 0
        if pct >= config.NEGATIVE_MOMENT_PCT:
            negatives = {e: emotions.get(e, 0) for e in NEGATIVE}
            if current is None:
                current = {"start": m["time"], "end": m["time"] + 60, "peak": pct, "emotions": Counter()}
                moments.append(current)
            current["end"] = m["time"] + 60
            current["peak"] = max(current["peak"], pct)
            current["emotions"].update(negatives)
        else:
            current = None
    for moment in moments:
        moment["main"] = main_emotion(dict(moment["emotions"]))
        moment["peak"] = round(moment["peak"])
        del moment["emotions"]
    return moments


def lesson_states(minutes):
    """Job 6: the learning states of a lesson, class % (estimated) averaged over the minutes that have them,
    or None (head direction off / older lessons)."""
    found = [json.loads(m["states"]) for m in minutes if "states" in m.keys() and m["states"]]
    if not found:
        return None
    return {s: round(sum(f.get(s, 0) for f in found) / len(found), 1) for s in ("distracted", "bored", "confused")}


def allowed(session, teacher_id):
    """A teacher opens only their own lessons (teacher_id None = head of department / viewer: all)."""
    return session is not None and (teacher_id is None or session["teacher_id"] == teacher_id)


# ---------------- Records page ----------------

def _capture_counts(session_ids):
    """{lesson id: (captures, accepted)} - numbers only (the photo column is never read)."""
    if not session_ids:
        return {}
    marks = ",".join("?" * len(session_ids))
    with db.connect() as connection:
        rows = connection.execute(
            f"SELECT lesson_id, COUNT(*) AS n, SUM({capture_store.ACCEPTED_SQL}) AS accepted FROM critical_captures "
            f"WHERE lesson_id IN ({marks}) GROUP BY lesson_id", list(session_ids)).fetchall()
    return {r["lesson_id"]: (r["n"], r["accepted"] or 0) for r in rows}


def _minutes_of(session_ids):
    if not session_ids:
        return {}
    marks = ",".join("?" * len(session_ids))
    found = {}
    with db.connect() as connection:
        for row in connection.execute(f"SELECT * FROM session_minutes WHERE session_id IN ({marks}) ORDER BY time",
                                      list(session_ids)):
            found.setdefault(row["session_id"], []).append(row)
    return found


def finished_lessons(teacher_id=None, start=None, end=None, class_id=None):
    """Finished lessons with their summary, class and teacher (newest first)."""
    sql = ("SELECT s.id, s.started_at, s.ended_at, s.class_name, s.class_id, s.teacher_id, s.demo, "
           "ss.duration_minutes, ss.avg_engagement, ss.avg_students, ss.high_pct, ss.medium_pct, ss.low_pct, "
           "ss.emotion_totals, ss.alerts_count, c.course_code, c.course_name, u.name AS teacher_name "
           "FROM sessions s JOIN session_summary ss ON ss.session_id = s.id "
           "LEFT JOIN classes c ON c.id = s.class_id LEFT JOIN users u ON u.id = s.teacher_id WHERE 1 = 1")
    params = []
    if not db.in_demo_database():
        sql += " AND s.demo = 0"                     # the real database: real lessons only
    for clause, value in ((" AND s.teacher_id = ?", teacher_id), (" AND s.started_at >= ?", start),
                          (" AND s.started_at < ?", end), (" AND s.class_id = ?", class_id)):
        if value is not None:
            sql += clause
            params.append(value)
    with db.connect() as connection:
        return connection.execute(sql + " ORDER BY s.started_at DESC", params).fetchall()


def class_text(lesson):
    return f"{lesson['course_code']} · {lesson['course_name']}" if lesson["course_code"] else lesson["class_name"]


def lesson_rows(teacher_id=None, start=None, end=None, class_id=None, emotion=None):
    """The Records table. start / end: dates (date objects), end included."""
    start_ts = datetime(start.year, start.month, start.day).timestamp() if start else None
    end_ts = (datetime(end.year, end.month, end.day) + timedelta(days=1)).timestamp() if end else None
    lessons = finished_lessons(teacher_id, start_ts, end_ts, class_id)
    ids = [l["id"] for l in lessons]
    captures, minutes = _capture_counts(ids), _minutes_of(ids)
    rows = []
    for l in lessons:
        main = main_emotion(json.loads(l["emotion_totals"]))
        if emotion and main != emotion:
            continue
        n_captures, n_accepted = captures.get(l["id"], (0, 0))
        rows.append({
            "id": l["id"], "date": clock(l["started_at"], "%Y-%m-%d"), "start": clock(l["started_at"]),
            "end": clock(l["ended_at"]), "duration_min": round(l["duration_minutes"]),
            "class": class_text(l), "class_id": l["class_id"], "teacher": l["teacher_name"] or "",
            "avg_engagement": round(l["avg_engagement"], 1), "main_emotion": main,
            "negative_moments": len(negative_moments(minutes.get(l["id"], []))),
            "captures": n_captures, "accepted": n_accepted, "started_at": l["started_at"],
            "states": lesson_states(minutes.get(l["id"], [])),          # Job 6 (estimated)
        })
    return rows


CSV_COLUMNS = [("date", "Date"), ("start", "Start time"), ("end", "End time"), ("duration_min", "Duration (min)"),
               ("class", "Class"), ("teacher", "Teacher"), ("avg_engagement", "Average engagement % (estimated)"),
               ("main_emotion", "Main emotion (estimated)"), ("negative_moments", "Negative-emotion moments"),
               ("captures", "Captures"), ("accepted", "Accepted cases")]
# (the learning states are shown on the Records page; the CSV keeps its columns so older exports still match)


def records_csv(rows, translate=lambda text: text):
    """Numbers only. Kurdish / Malay: a UTF-8 mark first, so Excel shows the letters correctly."""
    lines = [",".join('"' + translate(title) + '"' for _, title in CSV_COLUMNS)]
    for row in rows:
        cells = [translate((row[key] or "").capitalize()) if key == "main_emotion" else row[key]
                 for key, _ in CSV_COLUMNS]
        lines.append(",".join('"' + str(c).replace('"', '""') + '"' for c in cells))
    return "\n".join(lines) + "\n"


# ---------------- one lesson's report ----------------

def _records_between(records, start, end):
    return [r for r in records if r["total"] > 0 and start <= r["time"] < end]


def _avg_engagement(records):
    return sum(r["engagement_pct"] for r in records) / len(records) if records else None


def suggestion_effects(session_id, records):
    """Engagement 5 min before vs 5 min after each Coach suggestion and F9 answer ("after", not "because").
    A suggestion needs at least 3 of the 5 minutes with faces on both sides, else "not enough data"
    (a short lesson gives "not enough data" - 1-2 minutes would say too little)."""
    span = 60 * config.REPORT_EFFECT_MINUTES
    effects = []
    for m in db.get_coach_messages(session_id):
        if m["kind"] == "good":
            continue                                             # good news is not a suggestion
        action = (m["action"] if "action" in m.keys() and m["action"] else None) or \
            (TIPS_BY_ID[m["tip_id"]]["action"] if m["tip_id"] in TIPS_BY_ID else None)
        before = _records_between(records, m["time"] - span, m["time"])
        after = _records_between(records, m["time"] + 1, m["time"] + span + 1)
        covers = lambda part: bool(part) and part[-1]["time"] - part[0]["time"] >= 0.6 * span - 1
        enough = covers(before) and covers(after)
        e_before, e_after = _avg_engagement(before), _avg_engagement(after)
        effects.append({"time": clock(m["time"]), "kind": m["kind"], "action": action or "",
                        "before": round(e_before) if enough else None, "after": round(e_after) if enough else None,
                        "change": round(e_after - e_before, 1) if enough else None, "enough": enough})
    return effects


def _thirds(minutes):
    """The minutes in 3 parts of the lesson (start / middle / end)."""
    n = len(minutes)
    if n < 3:
        return {}
    size = n / 3
    return {name: minutes[round(i * size):round((i + 1) * size)] for i, name in enumerate(THIRDS)}


def _part_engagement(part):
    with_faces = [m for m in part if m["students_detected"]]
    return sum(m["engagement_pct"] for m in with_faces) / len(with_faces) if with_faces else None


def lowest_part(minutes):
    parts = {name: _part_engagement(p) for name, p in _thirds(minutes).items()}
    parts = {k: v for k, v in parts.items() if v is not None}
    return min(parts, key=parts.get) if parts else None


def _lesson_numbers(lesson, minutes):
    emotions = json.loads(lesson["emotion_totals"])
    return {"engagement": lesson["avg_engagement"], "low": lesson["low_pct"],
            "negative": negative_pct(emotions), "main": main_emotion(emotions),
            "moments": len(negative_moments(minutes)), "lowest_part": lowest_part(minutes)}


def previous_lesson(lesson):
    """The lesson of the same class just before this one (or None)."""
    sql = ("SELECT s.id, s.started_at, ss.* FROM sessions s JOIN session_summary ss ON ss.session_id = s.id "
           "WHERE s.class_id = ? AND s.started_at < ? AND ss.avg_students > 0"     # a lesson without faces says nothing
           + ("" if db.in_demo_database() else " AND s.demo = 0") + " ORDER BY s.started_at DESC LIMIT 1")
    with db.connect() as connection:
        return connection.execute(sql, (lesson["class_id"], lesson["started_at"])).fetchone()


def class_lessons(lesson, limit=5):
    """The last lessons of this class up to (and with) this one, oldest first."""
    sql = ("SELECT s.id, s.started_at, ss.* FROM sessions s JOIN session_summary ss ON ss.session_id = s.id "
           "WHERE s.class_id = ? AND s.started_at <= ? AND (ss.avg_students > 0 OR s.id = ?)"
           + ("" if db.in_demo_database() else " AND s.demo = 0") + " ORDER BY s.started_at DESC LIMIT ?")
    with db.connect() as connection:
        rows = connection.execute(sql, (lesson["class_id"], lesson["started_at"], lesson["id"], limit)).fetchall()
    return list(reversed(rows))


def patterns(lessons, minutes_by_id):
    """Simple patterns across the last lessons of this class (only with REPORT_PATTERN_LESSONS or more)."""
    if len(lessons) < config.REPORT_PATTERN_LESSONS:
        return {"enough": False, "count": len(lessons), "lines": []}
    numbers = [_lesson_numbers(l, minutes_by_id.get(l["session_id"], [])) for l in lessons]
    lines = []
    first, last = numbers[0]["engagement"], numbers[-1]["engagement"]
    change = round(last - first, 1)
    if change >= 3:
        lines.append(f"Estimated engagement went up over the last {len(lessons)} lessons ({round(first)}% → {round(last)}%).")
    elif change <= -3:
        lines.append(f"Estimated engagement went down over the last {len(lessons)} lessons ({round(first)}% → {round(last)}%).")
    else:
        lines.append(f"Estimated engagement stayed about the same over the last {len(lessons)} lessons "
                     f"(about {round(sum(n['engagement'] for n in numbers) / len(numbers))}%).")
    parts = Counter(n["lowest_part"] for n in numbers if n["lowest_part"])
    if parts:
        part, times = parts.most_common(1)[0]
        if times >= 2:
            lines.append(f"The {part} of the lesson was the weakest part in {times} of {len(lessons)} lessons.")
    mains = Counter(n["main"] for n in numbers if n["main"])
    if mains:
        emotion, times = mains.most_common(1)[0]
        lines.append(f"The most common emotion (estimated) was {emotion} in {times} of {len(lessons)} lessons.")
    with_moments = sum(1 for n in numbers if n["moments"])
    if with_moments:
        lines.append(f"Negative-emotion moments happened in {with_moments} of {len(lessons)} lessons.")
    return {"enough": True, "count": len(lessons), "lines": lines}


def next_lesson_tips(numbers, mix, effects, compared):
    """Three tips for the next lesson, by rules from the real numbers of this lesson (most important first)."""
    tips = []
    if numbers["lowest_part"] == "end":
        tips.append("Plan a short break or an activity before the last part of the lesson.")
    elif numbers["lowest_part"] == "start":
        tips.append("Start with a short question or activity to get the class going.")
    elif numbers["lowest_part"] == "middle":
        tips.append("Add a short activity in the middle of the lesson.")
    if numbers["moments"] >= 2:
        tips.append("Look at when the negative-emotion moments happened and add an example at that point.")
    if mix.get("sad", 0) + mix.get("fear", 0) >= 20:
        tips.append("Slow down at the hard parts and ask for questions.")
    if mix.get("angry", 0) + mix.get("disgust", 0) >= 10:
        tips.append("When the mood drops, try a change of method, for example group work or a demo.")
    # (not when the first tip already asks for an activity: the two said almost the same - 2026-11-24 review)
    if mix.get("neutral", 0) >= 50 and numbers["lowest_part"] not in ("start", "middle", "end"):
        tips.append("Add short activities or questions to keep interest up.")
    helped = [e for e in effects if e["enough"] and e["change"] is not None and e["change"] >= 5 and e["action"]]
    if helped:
        best = max(helped, key=lambda e: e["change"])
        tips.append(f"Use \"{best['action']}\" again: estimated engagement was higher after it.")
    if compared and compared["engagement"] <= -5:
        tips.append("Look at what was different in the previous lesson and repeat what worked.")
    for filler in ("Ask a quick question every 10-15 minutes.", "Keep what worked well in this lesson.",
                   "Check the room (light, heat, noise) before the lesson."):
        tips.append(filler)
    unique = []
    for tip in tips:
        if tip not in unique:
            unique.append(tip)
    return unique[:3]


def chart_points(minutes, width=600, height=160):
    """SVG polyline points for the engagement timeline (x = minute, y = 0-100 %)."""
    if not minutes:
        return ""
    step = width / max(len(minutes) - 1, 1)
    return " ".join(f"{round(i * step, 1)},{round(height - height * m['engagement'] / 100, 1)}"
                    for i, m in enumerate(minutes))


def build_report(session_id, teacher_id=None):
    """Everything the lesson report shows, or None (unknown lesson, still running, or another teacher's)."""
    session = db.get_session(session_id)
    if not allowed(session, teacher_id) or session["ended_at"] is None:
        return None
    lesson = next((l for l in finished_lessons(session["teacher_id"]) if l["id"] == session_id), None)
    if lesson is None:
        return None
    rows = db.get_minutes(session_id)
    records = db.get_records(session_id)
    emotions = json.loads(lesson["emotion_totals"])
    mix = shares(emotions)

    # 2 + 3. timeline and heatmap strip (one entry per minute)
    minutes = [{"clock": clock(m["time"]), "time": m["time"], "engagement": round(m["engagement_pct"], 1),
                "level": minute_level(m), "faces": m["students_detected"],
                "negative": round(negative_pct(json.loads(m["emotions"])), 1) if m["students_detected"] else 0,
                "main": main_emotion(json.loads(m["emotions"])), "high": m["high_count"],
                "medium": m["medium_count"], "low": m["low_count"],
                "head": json.loads(m["head"]) if "head" in m.keys() and m["head"] else None}
               for m in rows]
    with_faces = [m for m in minutes if m["faces"]]

    # 4. strongest and weakest 3 minutes
    ranked = sorted(with_faces, key=lambda m: m["engagement"])
    weakest = ranked[:3]
    # a short lesson: a minute is never "strongest" and "weakest" at the same time
    strongest = [m for m in reversed(ranked) if m not in weakest][:3]

    # 5. emotion mix + how it changed (start / middle / end of the lesson)
    changes = {}
    for name, part in _thirds(rows).items():
        counts = Counter()
        for m in part:
            counts.update(json.loads(m["emotions"]))
        changes[name] = {e: round(v) for e, v in shares(dict(counts)).items()}

    # 6. negative-emotion moments, with captures and accepted cases marked (times + numbers only)
    moments = negative_moments(rows)
    with db.connect() as connection:
        capture_rows = connection.execute(
            f"SELECT captured_at, CASE WHEN {capture_store.ACCEPTED_SQL} THEN 'accepted' ELSE status END AS status, "
            "emotion FROM critical_captures WHERE lesson_id = ? ORDER BY captured_at", (session_id,)).fetchall()
    captures = [{"time": utc_to_timestamp(c["captured_at"]), "status": c["status"], "emotion": c["emotion"]}
                for c in capture_rows]
    captures = [dict(c, clock=clock(c["time"])) for c in captures if c["time"]]
    for moment in moments:
        inside = [c for c in captures if moment["start"] <= c["time"] < moment["end"]]
        moment.update({"clock": clock(moment["start"]), "minutes": round((moment["end"] - moment["start"]) / 60),
                       "captures": len(inside), "accepted": sum(1 for c in inside if c["status"] == "accepted")})

    # 7. Coach suggestion effect
    effects = suggestion_effects(session_id, records)

    # 8. previous lesson of the same class
    numbers = _lesson_numbers(lesson, rows)
    previous = previous_lesson(lesson) if lesson["class_id"] is not None else None
    compared = None
    if previous is not None:
        before = _lesson_numbers(previous, db.get_minutes(previous["session_id"]))
        compared = {"date": clock(previous["started_at"], "%Y-%m-%d"),
                    "engagement": round(numbers["engagement"] - before["engagement"], 1),
                    "low": round(numbers["low"] - before["low"], 1),
                    "negative": round(numbers["negative"] - before["negative"], 1),
                    # one decimal, like the difference (before: "11.0 points lower (50% vs 60%)" did not add up)
                    "before_engagement": round(before["engagement"], 1), "now_engagement": round(numbers["engagement"], 1),
                    # low-engagement share and negative-emotion share are often the same number: then the
                    # report shows it once (2026-11-24 review: no duplicated line)
                    "negative_same_as_low": abs(round(numbers["low"] - before["low"], 1)
                                                - round(numbers["negative"] - before["negative"], 1)) < 0.5}

    # 9. patterns across the last lessons of this class
    history = class_lessons(lesson) if lesson["class_id"] is not None else []
    found = _minutes_of([l["session_id"] for l in history])
    pattern = patterns(history, found)

    # 10. three tips for the next lesson
    tips = next_lesson_tips(numbers, mix, effects, compared)

    # 11. quick questions, answered from the same numbers
    answers = quick_answers(with_faces, compared, effects, tips)

    # the timeline as SVG numbers: line + negative moments + capture marks
    width = 600
    step = width / max(len(minutes) - 1, 1)
    start = minutes[0]["time"] if minutes else lesson["started_at"]
    x_of = lambda t: round(min(max((t - start) / 60, 0), max(len(minutes) - 1, 0)) * step, 1)
    for moment in moments:
        moment["x1"], moment["x2"] = x_of(moment["start"]), x_of(moment["end"] - 60)
    for c in captures:
        c["x"] = x_of(c["time"])

    return {
        "id": session_id,
        "header": {"class": class_text(lesson), "teacher": lesson["teacher_name"] or "",
                   "date": clock(lesson["started_at"], "%Y-%m-%d"), "start": clock(lesson["started_at"]),
                   "end": clock(lesson["ended_at"]), "duration": round(lesson["duration_minutes"]),
                   "engagement": round(lesson["avg_engagement"], 1), "faces": round(lesson["avg_students"], 1),
                   "main_emotion": numbers["main"], "demo": bool(lesson["demo"])},
        "minutes": minutes, "chart": {"points": chart_points(minutes, width), "width": width, "height": 160,
                                      "step": round(step, 1)},
        "strongest": strongest, "weakest": weakest,
        "mix": [{"emotion": e, "pct": round(mix[e], 1)} for e in sorted(mix, key=lambda e: -mix[e])] if mix else [],
        "changes": changes,
        "moments": moments, "captures": captures,
        "accepted": sum(1 for c in captures if c["status"] == "accepted"),
        "effects": effects, "effects_enough": any(e["enough"] for e in effects),
        "compared": compared, "patterns": pattern, "tips": tips, "answers": answers,
        "instant": [{"clock": clock(i["time"]), "kind": i["kind"]} for i in db.get_instant_alerts(session_id)],
        "emotions": EMOTIONS,
        # Job 3: 👍/👎 answers on the AI Coach tips of this lesson (most helpful first) - numbers only
        "helpful_tips": [dict(t, text=TIP_TEXTS.get(t["tip_id"], t["tip_id"])) for t in db.coach_tip_summary(session_id)][:5],
        # Job 6: learning states, class % (estimated)
        "states": lesson_states(rows),
    }


def quick_answers(with_faces, compared, effects, tips):
    """The 4 quick question buttons, answered offline from the lesson's numbers."""
    answers = {}
    if with_faces:
        low = min(with_faces, key=lambda m: m["engagement"])
        answers["lowest"] = (f"Estimated attention was lowest at {low['clock']}: engagement {round(low['engagement'])}%, "
                             f"main emotion {low['main'] or 'unknown'}.")
    else:
        answers["lowest"] = "Not enough data: no faces were counted in this lesson."
    if compared is None:
        answers["better"] = "There is no earlier lesson of this class to compare with yet."
    elif compared["engagement"] >= 3:
        answers["better"] = (f"Yes: estimated engagement was {abs(compared['engagement'])} points higher than in the "
                             f"last lesson ({compared['now_engagement']}% vs {compared['before_engagement']}%).")
    elif compared["engagement"] <= -3:
        answers["better"] = (f"No: estimated engagement was {abs(compared['engagement'])} points lower than in the "
                             f"last lesson ({compared['now_engagement']}% vs {compared['before_engagement']}%).")
    else:
        answers["better"] = (f"About the same: {compared['now_engagement']}% vs {compared['before_engagement']}% "
                             f"in the last lesson.")
    usable = [e for e in effects if e["enough"]]
    if usable:
        best = max(usable, key=lambda e: e["change"])
        name = best["action"] or "the Coach message"
        answers["helped"] = (f"After \"{name}\" at {best['time']}, estimated engagement went from {best['before']}% "
                             f"to {best['after']}% ({best['change']:+} points).")
    else:
        answers["helped"] = "Not enough data: no suggestion had 5 minutes of numbers before and after it."
    answers["change"] = tips[0] if tips else "Keep what worked well in this lesson."
    return answers


# ---------------- head of department: weekly overview ----------------

def _week_start(text=None):
    if text:
        try:
            year, week = text.split("-W")
            return date.fromisocalendar(int(year), int(week), 1)
        except (ValueError, TypeError):
            pass
    today = date.today()
    return today - timedelta(days=today.weekday())


def _weighted(lessons):
    weight = sum(l["duration_minutes"] for l in lessons)
    if not lessons:
        return None
    if not weight:
        return sum(l["avg_engagement"] for l in lessons) / len(lessons)
    return sum(l["avg_engagement"] * l["duration_minutes"] for l in lessons) / weight


def weekly_overview(week=None):
    """Per class: estimated average engagement this week, the trend vs last week and the number of lessons.
    Sorted by class name - no ranking of teachers."""
    monday = _week_start(week)
    ts = lambda d: datetime(d.year, d.month, d.day).timestamp()
    # lessons where no face was counted (e.g. a camera test) say nothing about engagement: left out
    this_week = [l for l in finished_lessons(None, ts(monday), ts(monday + timedelta(days=7))) if l["avg_students"] > 0]
    last_week = [l for l in finished_lessons(None, ts(monday - timedelta(days=7)), ts(monday)) if l["avg_students"] > 0]
    by_class, before = {}, {}
    for l in this_week:
        by_class.setdefault(l["class_id"], []).append(l)
    for l in last_week:
        before.setdefault(l["class_id"], []).append(l)
    accepted = _capture_counts([l["id"] for l in this_week])
    rows = []
    for class_id, lessons in by_class.items():
        average = _weighted(lessons)
        previous = _weighted(before.get(class_id, []))
        rows.append({"class": class_text(lessons[0]), "lessons": len(lessons), "engagement": round(average, 1),
                     "trend": round(average - previous, 1) if previous is not None else None,
                     "accepted": sum(accepted.get(l["id"], (0, 0))[1] for l in lessons)})
    rows.sort(key=lambda r: r["class"])
    year, number, _ = monday.isocalendar()
    return {"week": f"{year}-W{number:02d}", "label": f"{monday:%d %b} - {monday + timedelta(days=6):%d %b %Y}",
            "previous": f"{(monday - timedelta(days=7)).isocalendar()[0]}-W{(monday - timedelta(days=7)).isocalendar()[1]:02d}",
            "next": f"{(monday + timedelta(days=7)).isocalendar()[0]}-W{(monday + timedelta(days=7)).isocalendar()[1]:02d}",
            "rows": rows}
