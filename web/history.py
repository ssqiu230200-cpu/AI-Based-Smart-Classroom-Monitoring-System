# ============================================================
# SMART CLASSROOM - Session history (Alerts page)
#   SessionSaver   writes the engine's events into the database (numbers only):
#                  per second, per minute, and a summary when the lesson ends
#   alerts_report  reads one session back and prepares the Alerts page numbers
# ============================================================

import json
import math
from collections import Counter
from datetime import datetime

from core import capture_rules, learning_states
from core.advisor import advice_for
from core.engagement import EMOTIONS
from core.lesson_summary import summarise_after_stop
from web import capture_reports, capture_service, capture_store
from database import db


class SessionSaver:
    """Connected to the engine as engine.listener. Saves the session start/end, one record
    per second, one row per minute, a summary at the end, every alert and every advice."""

    # Event -> database/db.py function that saves it (one call with the lesson id + the event's numbers)
    SAVE_CALLS = {"gap": "add_gap", "alert_resolved": "save_alert", "insight": "save_insight",
                  "suggestions": "save_suggestions", "tip_feedback": "add_tip_feedback", "tip_result": "add_tip_result",
                  "coach": "save_coach_message", "coach_check": "save_coach_check", "instant": "save_instant_alert",
                  "coach_tip_feedback": "save_coach_tip_feedback", "coach_tip_after": "save_coach_tip_after"}

    def __init__(self, writer=None):
        self.session_id = None          # database id of the running session
        # Phase 1: the background writer (database/db_writer.py). None = write at once (as before; tests and tools)
        self.writer = writer

    def _save(self, call, *args):
        """One write: into the background writer's queue (the camera loop never waits for the database),
        or straight into the database when there is no writer."""
        if self.writer is not None:
            self.writer.submit(call, *args)
        else:
            getattr(db, call)(*args)

    def __call__(self, event, data):
        if event == "session_started":
            # Phase 1: forget the previous lesson first - if saving the new one fails, nothing of it is written
            # into the old lesson, and the dashboard sees session_id None and refuses to run the lesson unsaved
            self.session_id = None
            self.session_id = db.start_session(data["started_at"], data["class_name"], data["demo"],
                                               data.get("teacher_id"), data.get("class_id"),
                                               data.get("students_informed"), data.get("interval_seconds"))
            # Critical emotion capture (only when switched on): keep the existing "Students were informed"
            # tick for THIS lesson - photos may only be captured in a lesson where it was given
            if capture_rules.is_enabled() and not data["demo"]:
                capture_store.record_consent(self.session_id, data.get("teacher_id"), data.get("students_informed"),
                                             data.get("capture_chosen"), data.get("class_id"), data.get("class_allowed"))
            self.meta = {"teacher_id": data.get("teacher_id"), "class_id": data.get("class_id"),
                         "started_at": data["started_at"]}
            self.minute = None          # the minute being collected now
            self.minute_records = []
            self.totals = {"seconds": 0, "faces": 0, "high": 0, "medium": 0, "low": 0,
                           "engagement_sum": 0.0, "seconds_with_faces": 0,
                           "emotions": {e: 0 for e in EMOTIONS}}
        elif self.session_id is None:
            return
        elif event == "critical_capture":           # one student's face crop: only queued (instant)
            capture_service.WORKER.submit(self.session_id, self.meta["teacher_id"], self.meta["class_id"], data)
        elif event == "record":
            record = data["record"]
            self._save("add_record", self.session_id, record)
            self._collect(record)
            if data["alert"]:                       # active alert: keep its peak/main emotion up to date
                self._save("save_alert", self.session_id, data["alert"])
        elif event in self.SAVE_CALLS:
            # gap (Phase 1: intervals without an observation, never a value), alert_resolved, insight, suggestions,
            # tip_feedback, tip_result, coach, coach_check, instant (Part 1 B), coach_tip_feedback + coach_tip_after
            # (Job 3: 👍 / 👎 and the engagement 5 min after) - all numbers + fixed words, in the order they happen
            self._save(self.SAVE_CALLS[event], self.session_id, data)
        elif event == "session_stopped":
            self._save_minute()
            if self.writer is not None:             # Phase 1: every second of the lesson is saved before the summary
                self.writer.flush()
            if data.get("expected_intervals") is not None:      # Phase 1: for recording coverage
                db.set_schedule(self.session_id, data.get("interval_seconds"), data["expected_intervals"])
            db.end_session(self.session_id, data["ended_at"])
            db.save_summary(self.session_id, self._summary(data["ended_at"]))
            # 2-3 sentences + 1 idea for the next lesson (code at once, the AI version in the background)
            summarise_after_stop(self.session_id, db)

    # ---------- per minute + whole lesson ----------

    def _collect(self, record):
        minute = int((record["time"] - self.meta["started_at"]) // 60)
        if self.minute is not None and minute != self.minute:
            self._save_minute()                     # a new minute started: save the last one
        self.minute = minute
        self.minute_records.append(record)

        t = self.totals                             # running totals for the summary
        t["seconds"] += 1
        t["faces"] += record["total"]
        for level in ("high", "medium", "low"):
            t[level] += record[level]
        if record["total"]:
            t["seconds_with_faces"] += 1
            t["engagement_sum"] += record["engagement_pct"]
        for emotion, count in record.get("emotion_counts", {}).items():
            t["emotions"][emotion] = t["emotions"].get(emotion, 0) + count

    def _save_minute(self):
        records = self.minute_records
        if not records:
            return
        with_faces = [r for r in records if r["total"]]
        if not with_faces:
            if any(r.get("interval") is not None for r in records):
                # Phase 1 (approved for NEW lessons only): a minute without any second with a usable face has
                # no engagement value - it is NOT saved as 0 %. Its seconds stay in `records` (quality no_faces).
                self.minute_records = []
                return
            with_faces = records                    # older behaviour, unchanged for records without an interval
        self._save("add_minute", self.session_id, {
            "time": self.meta["started_at"] + self.minute * 60,
            "students_detected": round(sum(r["total"] for r in records) / len(records), 1),
            "high_count": round(sum(r["high"] for r in records) / len(records), 1),
            "medium_count": round(sum(r["medium"] for r in records) / len(records), 1),
            "low_count": round(sum(r["low"] for r in records) / len(records), 1),
            "low_share": round(sum(r["low_share_pct"] for r in with_faces) / len(with_faces), 1),
            "engagement_pct": round(sum(r["engagement_pct"] for r in with_faces) / len(with_faces), 1),
            # average number of faces per emotion in this minute
            "emotions": {e: round(sum(r.get("emotion_counts", {}).get(e, 0) for r in records) / len(records), 2)
                         for e in EMOTIONS},
            # the activity of most seconds in this minute (Lecture / Group work / Quiz / Video)
            "activity": Counter(r.get("activity", "lecture") for r in records).most_common(1)[0][0],
            **minute_extras(records),
            # Job 6: learning states of this minute, class % (estimated), None without head direction
            "states": learning_states.class_pct(records),
        })
        self.minute_records = []

    def _summary(self, ended_at):
        t = self.totals
        faces = t["faces"] or 1
        alerts = db.get_alerts(self.session_id)
        return {
            **self.meta,
            "duration_minutes": round((ended_at - self.meta["started_at"]) / 60, 1),
            "avg_students": round(t["faces"] / t["seconds"], 1) if t["seconds"] else 0,
            "avg_engagement": round(t["engagement_sum"] / t["seconds_with_faces"], 1) if t["seconds_with_faces"] else 0,
            "high_pct": round(100 * t["high"] / faces, 1),
            "medium_pct": round(100 * t["medium"] / faces, 1),
            "low_pct": round(100 * t["low"] / faces, 1),
            "emotion_totals": t["emotions"],          # face-seconds per emotion
            "alerts_count": len(alerts),
            "longest_low_period": max([(a["ended_at"] or ended_at) - a["started_at"] for a in alerts], default=0),
        }


def minute_extras(records):
    """Part 1 A: head direction share, Far share and faces without an emotion, averaged over one minute.
    Only what the per-second records have (head direction off / Haar: no "head")."""
    faces = sum(r["total"] for r in records)
    extras = {"far_share": round(100 * sum(r.get("far") or 0 for r in records) / faces, 1) if faces else 0.0}
    heads = {}
    for r in records:
        for state, count in (r.get("head_counts") or {}).items():
            heads[state] = heads.get(state, 0) + count
    if sum(heads.values()):
        extras["head"] = {s: round(100 * c / sum(heads.values()), 1) for s, c in heads.items()}
    seconds = len(records)
    turned = sum(max(0, (r.get("not_readable") or 0) - (r.get("too_small") or 0)) for r in records)
    extras["skipped"] = {"dark": round(sum(r.get("low_quality") or 0 for r in records) / seconds, 2),
                         "turned": round(turned / seconds, 2),
                         "far": round(sum(r.get("too_small") or 0 for r in records) / seconds, 2)}
    return extras


def clock(timestamp, fmt="%H:%M"):
    return datetime.fromtimestamp(timestamp).strftime(fmt) if timestamp else None


def session_label(session):
    """e.g. '21 Oct 2026 · 09:02-09:50 · 3 alerts'"""
    end = clock(session["ended_at"]) or "now"
    demo = " · demo" if session["demo"] else ""
    alerts = session["alert_count"] if "alert_count" in session.keys() else None
    count = f" · {alerts} alert{'s' if alerts != 1 else ''}" if alerts is not None else ""
    return f"{clock(session['started_at'], '%d %b %Y')} · {clock(session['started_at'])}-{end}{count}{demo}"


def emotion_points(records, max_points=60):
    """The 7 emotions over the lesson: for each point, which % of the faces showed each emotion
    (from the CNN). Averaged into at most ~60 points (a 2-hour lesson has 7200 records)."""
    usable = [r for r in records if r["total"] > 0 and "emotions" in r.keys() and r["emotions"]]
    if not usable:
        return []
    start, end = usable[0]["time"], usable[-1]["time"]
    bucket = max(10, math.ceil((end - start + 1) / max_points))      # seconds per point
    groups = {}
    for record in usable:
        groups.setdefault(int((record["time"] - start) // bucket), []).append(record)
    time_format = "%H:%M" if bucket >= 60 else "%H:%M:%S"
    points = []
    for key, group in sorted(groups.items()):
        faces = sum(r["total"] for r in group)
        counts = {e: 0 for e in EMOTIONS}
        for r in group:
            for emotion, count in json.loads(r["emotions"]).items():
                counts[emotion] = counts.get(emotion, 0) + count
        points.append({"t": start + key * bucket, "time": clock(start + key * bucket, time_format),
                       "shares": {e: round(100 * counts[e] / faces, 1) for e in EMOTIONS}})
    return points


def lesson_summary_for(session_id):
    """The saved summary of a finished lesson, or None (still running / switched off)."""
    row = db.get_lesson_summary(session_id) if session_id else None
    return {"source": row["source"], "summary": row["summary"], "idea": row["idea"]} if row else None


def alerts_report(session_id, threshold, running_session_id=None, teacher_id=None):
    """Everything the Alerts page needs for one session.
    teacher_id: only that teacher's sessions (None = all, for the administrator)."""
    sessions = db.list_sessions(teacher_id=teacher_id)
    if session_id is None and sessions:
        session_id = sessions[0]["id"]               # newest session by default
    session = db.get_session(session_id) if session_id else None
    if session and teacher_id is not None and session["teacher_id"] != teacher_id:
        session = None                               # a teacher cannot open another teacher's lesson
    if capture_reports.on():               # the lesson list counts only the alerts that still count
        sessions = [{**dict(s), "alert_count": capture_reports.counted_alerts(s["id"], s["alert_count"])}
                    for s in sessions]
    using_capture = capture_store.lessons_using_capture() if capture_reports.on() else set()
    report = {
        "sessions": [{"id": s["id"], "label": session_label(s), **({"capture": True} if s["id"] in using_capture else {})}
                     for s in sessions],
        "session": None,
        "threshold": threshold,
        "kpis": {"alerts": 0, "active": 0, "resolved": 0, "highest": None, "longest": None},
        "points": [],
        "periods": [],
        "emotions": EMOTIONS,
        "alerts": [],
        "insights": [],
        "suggestions": None,
        "lesson_summary": None,
    }
    if session is None:
        return report
    report["lesson_summary"] = lesson_summary_for(session_id)

    # Advice of the AI teaching assistant in this session (newest first)
    for row in reversed(db.get_insights(session_id)):
        advice = advice_for(row["key"])
        if advice:
            severity, title, actions = advice
            report["insights"].append({"time": clock(row["time"], "%H:%M:%S"), "key": row["key"],
                                       "severity": severity, "title": title,
                                       "message": row["message"], "actions": actions})

    records = db.get_records(session_id)
    alerts = db.get_alerts(session_id)
    now = datetime.now().timestamp()
    report["session"] = {"id": session["id"], "label": session_label(session),
                         "running": session["id"] == running_session_id and session["ended_at"] is None}

    # Table rows
    for a in alerts:
        ongoing = a["ended_at"] is None
        report["alerts"].append({
            "time": clock(a["started_at"]),
            "peak_low_pct": a["peak_low_pct"],
            "not_participating": a["not_participating"],
            "total": a["total"],
            "duration_s": round((a["ended_at"] or now) - a["started_at"]),
            "ongoing": ongoing,
            "main_emotion": a["main_emotion"],
            "status": "Active" if ongoing else "Resolved",
        })
        if "why_numbers" in a.keys() and a["why_numbers"]:     # explainable alerts (upgrade Step B): "Why?"
            report["alerts"][-1].update({"number": a["number"], "explain": json.loads(a["why_numbers"])})

    # Critical emotion capture (only when switched on): alerts the lecturer rejected are shown as
    # "Rejected by lecturer" and not counted; the box shows the review numbers of this lesson
    counted = report["alerts"]
    if capture_reports.on():
        reviews = capture_store.alert_reviews(session_id)
        for row, a in zip(report["alerts"], alerts):
            row["lecturer"] = reviews.get(a["number"])          # "rejected" / "confirmed" / None
        counted = [row for row in report["alerts"] if row["lecturer"] != "rejected"]
        report["capture"] = capture_reports.review_box(lesson_ids=[session_id])

    # KPI cards
    kpis = report["kpis"]
    kpis["alerts"] = len(counted)
    kpis["active"] = sum(1 for a in counted if a["ongoing"])
    kpis["resolved"] = kpis["alerts"] - kpis["active"]
    if capture_reports.on():
        kpis["rejected_by_lecturer"] = len(report["alerts"]) - len(counted)
    with_students = [r for r in records if r["total"] > 0]
    if with_students:
        top = max(with_students, key=lambda r: r["low_share_pct"])
        kpis["highest"] = {"pct": top["low_share_pct"], "at": clock(top["time"]),
                           "not_participating": top["low"], "total": top["total"]}
    if counted:
        longest = max(counted, key=lambda a: a["duration_s"])
        kpis["longest"] = {"seconds": longest["duration_s"], "main_emotion": longest["main_emotion"]}

    # The last "What can I do?" suggestions of this lesson, with the teacher's feedback on them
    saved = db.latest_suggestions(session_id)
    if saved:
        feedback = {f["tip_id"]: f["verdict"] for f in db.get_tip_feedback(session_id)
                    if f["alert_number"] == saved["alert_number"]}
        report["suggestions"] = {"alert_number": saved["alert_number"], "source": saved["source"],
                                 "items": json.loads(saved["items"]), "feedback": feedback,
                                 "pending": False, "live": False}

    report["points"] = emotion_points(records)
    # Alert periods, shaded orange on the chart
    report["periods"] = [{"start": a["started_at"], "end": a["ended_at"] or now} for a in alerts]
    return report
