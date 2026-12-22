# ============================================================
# SMART CLASSROOM - demo data for the weekly report (numbers only)
# Creates 1 head of department, 4 teachers with 2 classes each, and 4 weeks
# of SIMULATED lessons (per-minute numbers, summaries, alerts, feedback), so the
# weekly report and feedback pages can be shown without a camera.
# All demo accounts use @demo.school, so they are easy to find and remove.
# Everything is written to the DEMO database only (demo_classroom.db) - the real database,
# real weekly report and results never contain simulated lessons. See them with start_demo.bat.
#
#   python tools\database\seed_demo.py            add the demo data
#   python tools\database\seed_demo.py --remove   delete all demo data again
#
# Demo logins (password for all: demo1234):
#   hod@demo.school (Head of department / Administrator)
#   aisha@demo.school, daniel@demo.school, mei@demo.school, ravi@demo.school (teachers)
# ============================================================

import argparse
import json
import os
import random
import sys
from datetime import date, datetime, timedelta

# Lets this script find config.py, core/ and web/ in the project folder
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from core.engagement import EMOTIONS, ENGAGEMENT_MAP
from database import db

DOMAIN = "@demo.school"
PASSWORD = "demo1234"
WEEKS = 4

# Each teacher has a typical engagement level; "thursday_dip" makes Thursday afternoons lower,
# "improving" makes engagement rise week by week - so the report has something to show.
TEACHERS = [
    {"name": "Aisha Rahman", "email": "aisha", "level": 72, "pattern": None,
     "classes": [("CSC584", "Artificial Intelligence", "Lab 2"), ("CSC649", "Data Mining", "Room 3.1")]},
    {"name": "Daniel Tan", "email": "daniel", "level": 60, "pattern": "thursday_dip",
     "classes": [("ITS662", "Network Security", "Lab 4"), ("ITS610", "Cloud Computing", "Room 2.4")]},
    {"name": "Mei Ling", "email": "mei", "level": 55, "pattern": "improving",
     "classes": [("CSC577", "Software Testing", "Room 1.2"), ("CSC510", "Human-Computer Interaction", "Lab 1")]},
    {"name": "Ravi Kumar", "email": "ravi", "level": 64, "pattern": None,
     "classes": [("ITT626", "Mobile Programming", "Lab 3"), ("ITT632", "Web Development", "Lab 5")]},
]
# (weekday, hour): first class Mon + Wed morning, second class Tue + Thu afternoon
SCHEDULE = [[(0, 9), (2, 9)], [(1, 14), (3, 14)]]
LEVEL_WEIGHTS = {"happy": 85, "surprise": 15, "neutral": 100, "sad": 50, "fear": 20, "angry": 15, "disgust": 15}
FEEDBACK_EXAMPLES = [
    (["camera"], "", "Medium"), (["too_many_alerts"], "", "Low"), (["count_wrong"], "", "Low"),
    (["other"], "Projector light makes faces too bright", "Medium"), (["slow"], "", "High"),
]


def split_level(count, level, rng):
    """Spreads the students of one engagement level over that level's emotions (from labels.json)."""
    emotions = [e for e in EMOTIONS if ENGAGEMENT_MAP[e] == level]
    weights = [LEVEL_WEIGHTS.get(e, 10) for e in emotions]
    result = {e: 0 for e in emotions}
    for _ in range(count):
        result[rng.choices(emotions, weights)[0]] += 1
    return result


def lesson_minutes(start, minutes, target, students, rng):
    """Per-minute class numbers for one simulated lesson around the target engagement %."""
    rows, mood = [], target + rng.uniform(-6, 6)
    for minute in range(minutes):
        mood += rng.uniform(-4, 4) - (0.12 if minute > 30 else 0)        # attention drifts down a little
        mood = max(25, min(90, mood))
        present = max(5, students + rng.randint(-2, 1))
        medium_share = rng.uniform(0.25, 0.45)
        high_share = max(0.0, min(1 - medium_share, mood / 100 - medium_share / 2))
        high = round(present * high_share)
        medium = min(present - high, round(present * medium_share))
        low = present - high - medium
        emotions = {e: 0 for e in EMOTIONS}
        for level, count in (("High", high), ("Medium", medium), ("Low", low)):
            emotions.update(split_level(count, level, rng))
        rows.append({"time": start + minute * 60, "students": present, "high": high, "medium": medium, "low": low,
                     "engagement": 100 * (high + 0.5 * medium) / present, "low_share": 100 * low / present,
                     "emotions": emotions})
    return rows


def low_periods(rows, threshold=25):
    """Alerts: 2+ minutes in a row above the threshold."""
    periods, start = [], None
    for i, row in enumerate(rows + [{"low_share": 0}]):
        if row["low_share"] > threshold:
            start = i if start is None else start
        elif start is not None:
            if i - start >= 2:
                periods.append(rows[start:i])
            start = None
    return periods


def remove_demo_data():
    with db.connect() as connection:
        users = [r["id"] for r in connection.execute("SELECT id FROM users WHERE email LIKE ?", (f"%{DOMAIN}",))]
        if not users:
            print("No demo data found.")
            return
        marks = ",".join("?" * len(users))
        sessions = [r["id"] for r in connection.execute(f"SELECT id FROM sessions WHERE teacher_id IN ({marks})", users)]
        if sessions:
            smarks = ",".join("?" * len(sessions))
            for table in ["records", "session_minutes", "session_summary", "alerts", "insights"]:
                connection.execute(f"DELETE FROM {table} WHERE session_id IN ({smarks})", sessions)
            connection.execute(f"DELETE FROM sessions WHERE id IN ({smarks})", sessions)
        connection.execute(f"DELETE FROM feedback WHERE teacher_id IN ({marks})", users)
        connection.execute(f"DELETE FROM classes WHERE teacher_id IN ({marks})", users)
        connection.execute(f"DELETE FROM users WHERE id IN ({marks})", users)
    print(f"Removed {len(users)} demo accounts and {len(sessions)} demo lessons.")


def add_demo_data(seed=42):
    rng = random.Random(seed)
    if db.get_user_by_email(f"hod{DOMAIN}"):
        print("Demo data already exists. Run with --remove first to create it again.")
        return
    db.create_user("Head of Department (demo)", f"hod{DOMAIN}", PASSWORD, "Administrator")
    now = datetime.now()
    this_monday = date.today() - timedelta(days=date.today().weekday())
    lessons = 0

    with db.connect() as connection:
        for teacher in TEACHERS:
            teacher_id = connection.execute(
                "INSERT INTO users (name, email, role, password_hash, created_at) VALUES (?, ?, 'Teacher', ?, ?)",
                (teacher["name"], teacher["email"] + DOMAIN, db.passwords.hash_password(PASSWORD),
                 now.isoformat(timespec="seconds"))).lastrowid
            for class_index, (code, name, room) in enumerate(teacher["classes"]):
                class_id = connection.execute(
                    "INSERT INTO classes (teacher_id, course_code, course_name, room) VALUES (?, ?, ?, ?)",
                    (teacher_id, code, name, room)).lastrowid
                students = rng.randint(18, 30)
                for week in range(WEEKS - 1, -1, -1):              # oldest week first
                    monday = this_monday - timedelta(weeks=week)
                    for weekday, hour in SCHEDULE[class_index]:
                        start_time = datetime.combine(monday + timedelta(days=weekday), datetime.min.time()) \
                            .replace(hour=hour, minute=rng.choice([0, 5, 10]))
                        if start_time + timedelta(minutes=50) > now:
                            continue                                  # no lessons in the future
                        target = teacher["level"] + rng.uniform(-5, 5)
                        if teacher["pattern"] == "thursday_dip" and weekday == 3:
                            target -= 18
                        if teacher["pattern"] == "improving":
                            target += (WEEKS - 1 - week) * 5
                        add_lesson(connection, rng, teacher_id, class_id, f"{code} · {name}",
                                   start_time.timestamp(), rng.randint(45, 55), target, students)
                        lessons += 1
            # A few feedback reports per teacher
            for week in range(WEEKS):
                if rng.random() < 0.6:
                    problems, other, severity = rng.choice(FEEDBACK_EXAMPLES)
                    created = datetime.combine(this_monday - timedelta(weeks=week, days=-rng.randint(0, 4)),
                                               datetime.min.time()).replace(hour=rng.randint(9, 16))
                    if created < now:
                        connection.execute(
                            "INSERT INTO feedback (teacher_id, class_id, problems, other_text, details, severity, "
                            "created_at, status, camera_status, fps, students_detected) "
                            "VALUES (?, NULL, ?, ?, '', ?, ?, ?, 'connected', 12.5, ?)",
                            (teacher_id, json.dumps(problems), other, severity, created.timestamp(),
                             rng.choice(["New", "Seen", "Fixed"]) if week else "New", rng.randint(15, 28)))
    print(f"Added 1 head of department, {len(TEACHERS)} teachers, {len(TEACHERS) * 2} classes "
          f"and {lessons} simulated lessons over {WEEKS} weeks.")
    print(f"Log in as hod{DOMAIN} (Administrator) or aisha{DOMAIN} (Teacher), password: {PASSWORD}")


def add_lesson(connection, rng, teacher_id, class_id, class_name, start, minutes, target, students):
    rows = lesson_minutes(start, minutes, target, students, rng)
    end = start + minutes * 60
    session_id = connection.execute(
        "INSERT INTO sessions (class_name, demo, started_at, ended_at, teacher_id, class_id) VALUES (?, 1, ?, ?, ?, ?)",
        (class_name, start, end, teacher_id, class_id)).lastrowid
    for row in rows:
        connection.execute(
            "INSERT INTO session_minutes (session_id, time, students_detected, high_count, medium_count, low_count, "
            "low_share, engagement_pct, emotions) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (session_id, row["time"], row["students"], row["high"], row["medium"], row["low"],
             round(row["low_share"], 1), round(row["engagement"], 1), json.dumps(row["emotions"])))
        # One record per minute is enough for the Alerts page chart of a demo lesson
        connection.execute(
            "INSERT INTO records (session_id, time, total, high, medium, low, engagement_pct, low_share_pct, "
            "emotions) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (session_id, row["time"], row["students"], row["high"], row["medium"], row["low"],
             round(row["engagement"], 1), round(row["low_share"], 1), json.dumps(row["emotions"])))
    periods = low_periods(rows)
    for number, period in enumerate(periods, start=1):
        peak = max(period, key=lambda r: r["low_share"])
        main = max((e for e in EMOTIONS if ENGAGEMENT_MAP[e] == "Low"), key=lambda e: sum(r["emotions"][e] for r in period))
        connection.execute(
            "INSERT INTO alerts (session_id, number, started_at, fired_at, ended_at, peak_low_pct, peak_at, "
            "not_participating, total, main_emotion) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (session_id, number, period[0]["time"], period[0]["time"] + 30, period[-1]["time"] + 60,
             round(peak["low_share"], 1), peak["time"], peak["low"], peak["students"], main))
    faces = sum(r["students"] for r in rows)
    totals = {e: sum(r["emotions"][e] for r in rows) * 60 for e in EMOTIONS}          # face-seconds
    connection.execute(
        "INSERT INTO session_summary (session_id, teacher_id, class_id, started_at, duration_minutes, avg_students, "
        "avg_engagement, high_pct, medium_pct, low_pct, emotion_totals, alerts_count, longest_low_period) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (session_id, teacher_id, class_id, start, minutes, round(faces / len(rows), 1),
         round(sum(r["engagement"] for r in rows) / len(rows), 1),
         round(100 * sum(r["high"] for r in rows) / faces, 1), round(100 * sum(r["medium"] for r in rows) / faces, 1),
         round(100 * sum(r["low"] for r in rows) / faces, 1), json.dumps(totals), len(periods),
         max([len(p) * 60 for p in periods], default=0)))


def use_demo_database():
    """All demo data goes to the separate demo database (config.DEMO_DATABASE_PATH), never the real one.
    Demo accounts and classes get ids from 100000 up, so they never clash with the real accounts
    that are copied in each time demo mode starts."""
    db.init_db()                       # the real database exists (it is only read)
    db.prepare_demo_database()
    with db.connect() as connection:
        for table in ("users", "classes"):
            row = connection.execute("SELECT seq FROM sqlite_sequence WHERE name = ?", (table,)).fetchone()
            if row is None:
                connection.execute("INSERT INTO sqlite_sequence (name, seq) VALUES (?, 100000)", (table,))
            elif row["seq"] < 100000:
                connection.execute("UPDATE sqlite_sequence SET seq = 100000 WHERE name = ?", (table,))


def main():
    parser = argparse.ArgumentParser(description="Add or remove demo data for the weekly report.")
    parser.add_argument("--remove", action="store_true", help="delete all demo data (@demo.school)")
    args = parser.parse_args()
    use_demo_database()
    print("Using the demo database:", db.config.DEMO_DATABASE_PATH)
    if args.remove:
        remove_demo_data()
    else:
        add_demo_data()


if __name__ == "__main__":
    main()
