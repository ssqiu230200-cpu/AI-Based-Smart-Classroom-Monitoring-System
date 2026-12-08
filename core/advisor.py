# ============================================================
# SMART CLASSROOM - AI teaching assistant ("advisor")
# Looks at the REAL-TIME emotions of the whole class (from the CNN)
# over the last minutes and decides what the teacher could do now.
#
#   CNN (each face)  ->  class emotion mix per second  ->  advisor rules  ->  insight + actions
#
# - Runs on this computer only (no online AI service, nothing leaves the PC).
# - Talks about the WHOLE CLASS only, never about one student.
# - Every insight shows the numbers it is based on ("why"), so the teacher
#   (and the examiner) can see how the decision was made.
# - Facial expressions are not a diagnosis: no medical words, only suggestions.
# ============================================================

import time

import config

WINDOW_SECONDS = 60          # "now" = the class over the last minute
LONG_WINDOW_SECONDS = 180    # for slow changes (passive class, trends)
MIN_SECONDS_WITH_FACES = 20  # a situation must last at least 20 s before the advisor speaks
MIN_STUDENTS = config.ADVISOR_MIN_STUDENTS   # fewer faces = no class picture yet
REPEAT_AFTER_SECONDS = 180   # the same advice is not repeated for 3 minutes

SEVERITY_ORDER = {"warning": 0, "attention": 1, "info": 2, "positive": 3}

# What the teacher can do for each situation (shown on the dashboard)
ADVICE = {
    "low_mood": {
        "severity": "warning",
        "title": "Many students look sad or tired",
        "actions": ["Take a 2-minute break or a short stretch.",
                    "Check in with the class: ask how they are doing with the topic.",
                    "Switch to a lighter or more active task for a few minutes."],
    },
    "anxiety": {
        "severity": "warning",
        "title": "Some students look worried",
        "actions": ["Slow down and recap the last point step by step.",
                    "Invite questions without pressure (in pairs or anonymously).",
                    "Reassure the class about what is expected of them."],
    },
    "frustration": {
        "severity": "warning",
        "title": "Signs of frustration in the class",
        "actions": ["Check if the task is too hard: show a worked example.",
                    "Let students work in pairs or small groups.",
                    "Check the room: heat, noise and light."],
    },
    "low_engagement": {
        "severity": "attention",
        "title": "Many students show low engagement",
        "actions": ["Ask the class a quick question or run a short poll.",
                    "Switch the activity for a few minutes: an example, pair work or a demo."],
    },
    "dropping": {
        "severity": "attention",
        "title": "Engagement is dropping",
        "actions": ["Change the pace or the activity now.",
                    "Summarise the key point and ask the class a question."],
    },
    "passive": {
        "severity": "attention",
        "title": "The class looks passive",
        "actions": ["Ask a direct question or run a quick poll.",
                    "Use a short activity: think-pair-share or a mini quiz.",
                    "Show an example, a short video or a demo."],
    },
    "fewer_faces": {
        "severity": "info",
        "title": "Fewer faces are visible",
        "actions": ["Check the camera angle and whether students are looking away or have left."],
    },
    "strong_reaction": {
        "severity": "info",
        "title": "Strong reactions in the class",
        "actions": ["Good moment to ask what surprised them and check understanding."],
    },
    "recovering": {
        "severity": "positive",
        "title": "Engagement is recovering",
        "actions": ["Your last change worked - keep this activity going."],
    },
    "engaged": {
        "severity": "positive",
        "title": "The class is engaged",
        "actions": ["Keep going: good moment for a harder question or new content."],
    },
    # When no special situation is found: advice that fits the most common emotion right now
    "steady": {
        "severity": "info",
        "title": "Current class mood",
        "actions": [],      # chosen from STEADY_ACTIONS below
    },
}

# Advice for the "steady" reading, by the most common emotion in the last minute
STEADY_ACTIONS = {
    "happy": ["The class is in a good mood: keep the current activity going.",
              "Use this moment to introduce something new or more challenging."],
    "surprise": ["Students are reacting strongly: ask what surprised them.",
                 "Check understanding with a quick question."],
    "neutral": ["The class is calm and focused: keep them involved with a question every few minutes.",
                "A short example or a quick poll keeps attention high."],
    "sad": ["Some students look low: a short check-in or an encouraging word can help.",
            "Consider a lighter or more active task soon."],
    "fear": ["Some students look unsure: recap the last point and invite questions."],
    "angry": ["Some students look annoyed: check if the task is clear and not too hard."],
    "disgust": ["Some students look uncomfortable: check the topic and the room (heat, noise, light)."],
}

from core.engagement import EMOTIONS     # emotion names come from models/labels.json


# ---------------- 1. summarise the recent class numbers ----------------

def summarize(timeline, now):
    """Turns the per-second records (newest last) into class percentages.
    Returns None when there is not enough data yet."""
    recent, long, early = [], [], []
    for record in reversed(timeline):                 # newest first, stop when too old
        age = now - record["time"]
        if age > LONG_WINDOW_SECONDS + 60:
            break
        if record["total"] < MIN_STUDENTS:
            continue
        if age <= WINDOW_SECONDS:
            recent.append(record)
        if age <= LONG_WINDOW_SECONDS:
            long.append(record)
        if LONG_WINDOW_SECONDS - 30 <= age <= LONG_WINDOW_SECONDS + 30:
            early.append(record)                       # about 3 minutes ago, for the trend
    if len(recent) < MIN_SECONDS_WITH_FACES:
        return None

    def shares(records):
        faces = sum(r["total"] for r in records)
        result = {e: sum(r["emotion_counts"].get(e, 0) for r in records) / faces for e in EMOTIONS}
        # The rules below look for these emotions; 0 if the model does not have one of them
        for e in ["angry", "disgust", "fear", "happy", "neutral", "sad", "surprise"]:
            result.setdefault(e, 0.0)
        return result

    def average(records, key):
        return sum(r[key] for r in records) / len(records)

    first_minute = [r for r in timeline[:90] if r["total"] >= MIN_STUDENTS]
    return {
        "seconds": len(recent),
        "long_seconds": len(long),           # how much of the 3-minute window really has data
        "students": round(average(recent, "total")),
        "shares": shares(recent),
        "long_shares": shares(long),
        "engagement": average(recent, "engagement_pct"),
        "low_share": average(recent, "low_share_pct"),
        "engagement_before": average(early, "engagement_pct") if len(early) >= 10 else None,
        "students_at_start": average(first_minute, "total") if len(first_minute) >= 20 else None,
    }


# ---------------- 2. the rules (each returns a message or None) ----------------

def pct(value):
    return f"{round(100 * value)}%"


def rule_low_mood(s):
    if s["shares"]["sad"] >= 0.30:
        return f"{pct(s['shares']['sad'])} of the faces looked sad in the last minute."


def rule_anxiety(s):
    if s["shares"]["fear"] >= 0.18:
        return f"{pct(s['shares']['fear'])} of the faces showed fear or worry in the last minute."


def rule_frustration(s):
    angry = s["shares"]["angry"] + s["shares"]["disgust"]
    if angry >= 0.18:
        return f"{pct(angry)} of the faces looked angry or annoyed in the last minute."


def rule_low_engagement(s):
    # Same limit as the alert threshold, so the assistant never calls a disengaged class "fine"
    if s["low_share"] > config.ALERT_THRESHOLD:
        return f"{round(s['low_share'])}% of the faces showed low engagement in the last minute."


def rule_dropping(s):
    before = s["engagement_before"]
    if before is not None and s["engagement"] <= before - 15:
        return f"Class engagement fell from {round(before)}% to {round(s['engagement'])}% in about 3 minutes."


def rule_passive(s):
    long = s["long_shares"]
    if s["long_seconds"] < 150:              # only judge "passive" with about 3 minutes of data
        return None
    if long["neutral"] >= 0.60 and long["happy"] + long["surprise"] <= 0.15:
        return (f"For about 3 minutes {pct(long['neutral'])} of the faces were neutral "
                f"and only {pct(long['happy'] + long['surprise'])} looked engaged.")


def rule_fewer_faces(s):
    start = s["students_at_start"]
    if start and s["students"] <= 0.6 * start:
        return f"About {s['students']} faces are visible now, compared with {round(start)} at the start."


def rule_strong_reaction(s):
    if s["shares"]["surprise"] >= 0.30:
        return f"{pct(s['shares']['surprise'])} of the faces looked surprised in the last minute."


def rule_recovering(s):
    before = s["engagement_before"]
    if before is not None and s["engagement"] >= before + 15 and s["engagement"] >= 55:
        return f"Class engagement rose from {round(before)}% to {round(s['engagement'])}% in about 3 minutes."


def rule_engaged(s):
    if s["engagement"] >= 70 and s["low_share"] <= 15:
        return f"Class engagement is {round(s['engagement'])}% and only {round(s['low_share'])}% look disengaged."


RULES = {
    "low_mood": rule_low_mood, "anxiety": rule_anxiety, "frustration": rule_frustration,
    "low_engagement": rule_low_engagement, "dropping": rule_dropping, "passive": rule_passive, "fewer_faces": rule_fewer_faces,
    "strong_reaction": rule_strong_reaction, "recovering": rule_recovering, "engaged": rule_engaged,
}


def evidence(s):
    """The 'why': the numbers the advice is based on."""
    top = [item for item in sorted(s["shares"].items(), key=lambda item: -item[1])[:3] if item[1] > 0]
    mix = ", ".join(f"{emotion} {pct(share)}" for emotion, share in top)
    return (f"Based on the last {s['seconds']} s: about {s['students']} students, {mix}; "
            f"class engagement {round(s['engagement'])}%.")


# ---------------- 3. the advisor ----------------

class Advisor:
    def __init__(self):
        self.reset()

    def reset(self):
        """New session: forget everything."""
        self.current = []           # situations that are true right now (most important first)
        self.history = []           # every insight shown in this session
        self.last_shown = {}        # rule -> time it was last shown

    def update(self, now, timeline):
        """Call once per second with the per-second records.
        Returns the NEW insights (to notify the teacher), already added to history."""
        summary = summarize(timeline, now)
        if summary is None:
            self.current = []
            return []
        why = evidence(summary)
        current = []
        for key, rule in RULES.items():
            message = rule(summary)
            if message:
                current.append(make_insight(key, message, why, now))
        if not current:
            current.append(steady_insight(summary, why, now))     # always some advice from the real data
        current.sort(key=lambda insight: SEVERITY_ORDER[insight["severity"]])
        self.current = current

        new = []
        for insight in current:
            if now - self.last_shown.get(insight["key"], float("-inf")) >= REPEAT_AFTER_SECONDS:
                self.last_shown[insight["key"]] = now
                self.history.append(insight)
                new.append(insight)
        return new


def steady_insight(summary, why, now):
    """No special situation: describe the main emotion right now and give advice that fits it."""
    emotion, share = max(summary["shares"].items(), key=lambda item: item[1])
    message = (f"Most faces look {emotion} ({pct(share)}) and class engagement is "
               f"{round(summary['engagement'])}%.")
    actions = STEADY_ACTIONS.get(emotion, ["Keep observing the class and check in if the mood changes."])
    insight = make_insight("steady", message, why, now, actions=actions)
    insight["saved_key"] = f"steady:{emotion}"      # so the right advice can be shown again later
    return insight


def best_suggestion(numbers, exclude=(), preferred=(), working=()):
    """ONE action for the Coach (core/coach.py): the first of `preferred` (e.g. the AI / standard tips
    already shown for the alert) that is not excluded, else the best-fitting tip from core/tips.json.
    working: tip ids that helped this teacher before (best first) - among the 3 tips that fit the
    situation, one of these is chosen first.
    numbers: from ai_assistant.build_lesson_numbers. Returns {tip_id, action, why} or None."""
    from core.ai_assistant import standard_suggestions
    for item in preferred or ():
        if item["tip_id"] not in exclude:
            return item
    options = [o for o in standard_suggestions(numbers, tried_ids=list(exclude)) if o["tip_id"] not in exclude]
    rank = {tip_id: i for i, tip_id in enumerate(working or ())}
    options.sort(key=lambda o: rank.get(o["tip_id"], len(rank)))      # stable: fit order kept otherwise
    if options and options[0]["tip_id"] in rank:
        options[0] = {**options[0], "why": options[0]["why"] + " It helped in your earlier lessons."}
    return options[0] if options else None


def advice_for(saved_key):
    """(severity, title, actions) for a key saved in the database, e.g. 'passive' or 'steady:neutral'."""
    key, _, emotion = saved_key.partition(":")
    if key not in ADVICE:
        return None
    advice = ADVICE[key]
    actions = STEADY_ACTIONS.get(emotion, []) if key == "steady" else advice["actions"]
    return advice["severity"], advice["title"], actions


def make_insight(key, message, why, now, actions=None):
    advice = ADVICE[key]
    return {
        "id": f"{key}-{int(now)}",
        "key": key,
        "severity": advice["severity"],
        "title": advice["title"],
        "message": message,
        "actions": actions or advice["actions"],
        "why": why,
        "time": now,
        "clock": time.strftime("%H:%M:%S", time.localtime(now)),
    }
