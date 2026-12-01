# ============================================================
# SMART CLASSROOM - Learning states (Job 6, 2026-11-23): 3 ESTIMATED states from what the system already reads
# (my CNN's emotion + the head direction from the YuNet points). No new model, no training, nothing about who
# a student is - only how long the same anonymous face has shown a pattern, and then CLASS percentages.
#
#   Distracted          the same face is "looking away" (head turned to the side) for more than 10 s
#   Possibly bored      neutral + looking down or away for more than 60 s, while no writing is expected
#                       (not during group work or a quiz; a head-down student in a lecture may still be writing -
#                       the camera cannot see the paper, so the state says "possibly")
#   Possibly confused   sad, fear or surprise while facing the teacher for more than 5 s
#
# All shown as "estimated" class % only (AI Coach panel, F9, lesson report, Records). Per face only a start time
# is kept in memory per condition; it is forgotten when the face leaves or the lesson stops.
# ============================================================

import config

STATES = ("distracted", "bored", "confused")
SECONDS = {"distracted": 10, "bored": 60, "confused": 5}
CONFUSED_EMOTIONS = ("sad", "fear", "surprise")
WRITING_ACTIVITIES = ("group", "quiz")          # writing is expected here: never "bored"


def conditions(student, activity="lecture"):
    """Which of the 3 conditions are true for one face right now (head direction needed)."""
    head, emotion = student.get("head"), student.get("emotion")
    if head is None:
        return set()
    readable = student.get("emotion_readable", True) and emotion not in (None, "unknown")
    found = set()
    if head == "side":
        found.add("distracted")
    if readable and emotion == "neutral" and head in ("side", "down") and activity not in WRITING_ACTIVITIES:
        found.add("bored")
    if readable and emotion in CONFUSED_EMOTIONS and head == "facing":
        found.add("confused")
    return found


class LearningStates:
    """Per anonymous face: since when each condition has been true (memory only). Class numbers out."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.since = {}                 # anon id -> {state: time the condition started}

    def update(self, now, students, activity="lecture"):
        """Call with the newest faces. Returns {"faces": n with a head direction, "distracted": n, ...}."""
        counts = dict.fromkeys(STATES, 0)
        seen, faces = set(), 0
        for s in students:
            sid = s.get("id")
            if sid is None or s.get("head") is None:
                continue
            seen.add(sid)
            faces += 1
            now_true = conditions(s, activity)
            starts = self.since.setdefault(sid, {})
            for state in STATES:
                if state in now_true:
                    starts.setdefault(state, now)
                    if now - starts[state] > SECONDS[state]:
                        counts[state] += 1
                else:
                    starts.pop(state, None)
        for sid in list(self.since):
            if sid not in seen:
                del self.since[sid]     # face left: forget it
        counts["faces"] = faces
        return counts


def class_pct(records):
    """{state: % of faces (estimated)} over per-second records that have "states", or None without data."""
    with_states = [r for r in records if r.get("states") and r["states"].get("faces")]
    faces = sum(r["states"]["faces"] for r in with_states)
    if not faces:
        return None
    return {state: round(100 * sum(r["states"][state] for r in with_states) / faces, 1) for state in STATES}


def enabled():
    return getattr(config, "LEARNING_STATES", True)
