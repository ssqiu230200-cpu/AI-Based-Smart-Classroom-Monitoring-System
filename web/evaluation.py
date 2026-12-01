# ============================================================
# SMART CLASSROOM - Proof with real use (Chapter 4 and 5)
#   1. Real-class check: an observer writes down the minutes the class looked bored;
#      we compare them with the system's low-engagement alerts (matches, missed, false alerts).
#   2. SUS questionnaire (System Usability Scale): 10 questions, score out of 100.
# Numbers only: minutes, counts, answers 1-5. No names of students, no images.
# ============================================================

import csv
import io
import re
from datetime import datetime

import config
from web.i18n import translate

# The 10 standard SUS statements (Brooke, 1996). Answers: 1 = strongly disagree ... 5 = strongly agree.
SUS_QUESTIONS = [
    "I think that I would like to use this system frequently.",
    "I found the system unnecessarily complex.",
    "I thought the system was easy to use.",
    "I think that I would need the support of a technical person to be able to use this system.",
    "I found the various functions in this system were well integrated.",
    "I thought there was too much inconsistency in this system.",
    "I would imagine that most people would learn to use this system very quickly.",
    "I found the system very cumbersome to use.",
    "I felt very confident using the system.",
    "I needed to learn a lot of things before I could get going with this system.",
]


def sus_score(answers):
    """SUS score 0-100: odd questions (positive) give answer-1, even questions (negative) give 5-answer;
    the sum (0-40) x 2.5. answers: list of 10 numbers from 1 to 5."""
    if len(answers) != 10 or any(not isinstance(a, int) or not 1 <= a <= 5 for a in answers):
        raise ValueError("SUS needs 10 answers from 1 to 5.")
    total = sum((a - 1) if i % 2 == 0 else (5 - a) for i, a in enumerate(answers))
    return total * 2.5


def sus_grade(score):
    """Common reading of SUS scores (Bangor et al., 2009): 68 is average."""
    if score >= 85:
        return "Excellent"
    if score >= 71:
        return "Good"
    if score >= 51:
        return "OK"
    return "Poor"


# ---------------- real-class check ----------------

def parse_minutes(text, lesson_minutes):
    """'5, 12-14, 30' -> [5, 12, 13, 14, 30] (minutes from the lesson start, 0 = first minute).
    Raises ValueError for anything that is not a minute inside the lesson."""
    minutes = set()
    for part in re.split(r"[,\s;]+", text.strip()):
        if not part:
            continue
        match = re.fullmatch(r"(\d{1,3})(?:-(\d{1,3}))?", part)
        if not match:
            raise ValueError(f"'{part}' is not a minute or a range like 12-14.")
        first, last = int(match.group(1)), int(match.group(2) or match.group(1))
        if last < first or last > lesson_minutes:
            raise ValueError(f"'{part}' is outside the lesson (0-{lesson_minutes} min).")
        minutes.update(range(first, last + 1))
    return sorted(minutes)


def episodes(minutes):
    """[3, 4, 5, 9] -> [(3, 5), (9, 9)]: runs of minutes next to each other."""
    runs = []
    for minute in minutes:
        if runs and minute == runs[-1][1] + 1:
            runs[-1] = (runs[-1][0], minute)
        else:
            runs.append((minute, minute))
    return runs


def compare(observed, alert_periods, tolerance=None):
    """Observer minutes vs system alerts (both in minutes from the lesson start).
    observed: sorted minutes the observer marked "looked bored".
    alert_periods: [(first_minute, last_minute)] of each alert's low period.
    An observed episode is MATCHED if an alert overlaps it (± tolerance minutes), else MISSED.
    An alert that overlaps no observed episode is a FALSE ALERT."""
    tolerance = config.REAL_CHECK_TOLERANCE_MINUTES if tolerance is None else tolerance

    def overlaps(a, b):
        return a[0] - tolerance <= b[1] and b[0] - tolerance <= a[1]

    seen = episodes(observed)
    matched = [e for e in seen if any(overlaps(e, p) for p in alert_periods)]
    false_alerts = [p for p in alert_periods if not any(overlaps(p, e) for e in seen)]
    true_alerts = len(alert_periods) - len(false_alerts)
    return {
        "observed_episodes": len(seen),
        "alerts": len(alert_periods),
        "matches": len(matched),
        "missed": len(seen) - len(matched),
        "false_alerts": len(false_alerts),
        # share of the bored periods the system caught / share of alerts that were right
        "caught_pct": round(100 * len(matched) / len(seen), 1) if seen else None,
        "correct_alerts_pct": round(100 * true_alerts / len(alert_periods), 1) if alert_periods else None,
        "episodes": [{"from": a, "to": b, "matched": (a, b) in matched} for a, b in seen],
        "alert_periods": [{"from": a, "to": b, "false": (a, b) in false_alerts} for a, b in alert_periods],
    }


def alert_periods_in_minutes(session, alerts):
    """Each alert's low period (started_at -> ended_at) in whole minutes from the lesson start."""
    start = session["started_at"]
    end = session["ended_at"] or start
    return [(int((a["started_at"] - start) // 60), int(((a["ended_at"] or end) - start) // 60)) for a in alerts]


# ---------------- CSV for the report ----------------

def to_csv(header, rows, lang="en"):
    """CSV text with the header in the teacher's language. Kurdish / Malay files start with a
    UTF-8 mark (BOM), so Excel shows the Kurdish letters correctly."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([translate(h, lang) for h in header])
    writer.writerows(rows)
    return ("﻿" if lang != "en" else "") + out.getvalue()


def real_checks_csv(checks, lang="en"):
    return to_csv(["Date", "Lesson", "Observed minutes", "Observed periods", "Alerts", "Matches", "Missed",
                   "False alerts", "Caught %", "Correct alerts %"],
                  [[datetime.fromtimestamp(c["created_at"]).strftime("%Y-%m-%d %H:%M"), c["session_id"],
                    c["observed"], c["observed_episodes"], c["alerts"], c["matches"], c["missed"],
                    c["false_alerts"], c["caught_pct"], c["correct_alerts_pct"]] for c in checks], lang)


def sus_csv(answers, lang="en"):
    return to_csv(["Date", "Participant", "Role"] + [f"Q{i}" for i in range(1, 11)] + ["SUS score"],
                  [[datetime.fromtimestamp(a["created_at"]).strftime("%Y-%m-%d %H:%M"), a["participant"],
                    translate(a["role"], lang)] + a["answers"] + [a["score"]] for a in answers], lang)
