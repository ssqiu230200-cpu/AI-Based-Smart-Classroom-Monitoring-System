# ============================================================
# SMART CLASSROOM - AI Coach panel (Job 3, 2026-11-23): ALWAYS on the Live Monitor during a lesson
#
# Why it was needed: the Coach (core/coach.py) is silent in the first 5 minutes and then only speaks at a
# 10-minute class check or an urgent change - in short lessons the teacher saw almost no tips.
# This panel refreshes every 30 s from the LAST MINUTE's emotions + head direction + learning states:
#   level (Good / Watch / Act), emotion bars, 1 main tip + 2 extra tips, each with a tip TYPE (icon)
#   too little data -> it says so (never empty)
# 👍 Useful / 👎 Not useful on every tip: tip type, situation, answer and the class engagement 5 min before and
# 5 min after are saved (numbers only). Tips marked useful AND followed by better engagement ("after", not
# "because") are preferred next time; the main tip changes when another one fits, so there is variety.
# Offline, class numbers only, display only (it never changes the camera loop), a few ms every 30 s.
# ============================================================

import threading
import time

import config
from core import f9_answer, learning_states
from core.coach import average, level_for

# Tip catalogue: id -> (type, English text). Types have an icon on the page (gold inline SVG).
TIP_TYPES = ("question", "example", "slow", "pause", "group", "keep")
TIPS = {
    "ask_question": ("question", "Ask the class a short question."),
    "any_questions": ("question", "Ask: \"Any questions so far?\""),
    "ask_what_helps": ("question", "Ask the class what would help."),
    "give_example": ("example", "Give a concrete example."),
    "simpler_words": ("example", "Repeat the main point in simpler words."),
    "one_more_example": ("example", "Give one more example of this point."),
    "slow_down": ("slow", "Slow down a little."),
    "recap": ("slow", "Recap the last two minutes."),
    "short_break": ("pause", "Take a 2-minute break."),
    "stretch": ("pause", "Ask everyone to stand up and stretch."),
    "short_activity": ("group", "Start a short activity."),
    "pair_task": ("group", "Give a 2-minute pair task."),
    "group_work": ("group", "Switch to group work or a demo."),
    "keep_style": ("keep", "Keep the same style."),
    "check_later": ("keep", "Keep going and check again in a few minutes."),
}
# Situation -> tips in order of fit. Learning states first (the student's rules): confused -> example,
# bored -> an activity, distracted -> a question; then the F9 emotion rules (core/f9_answer.py).
SITUATIONS = {
    "confused": ["give_example", "simpler_words", "slow_down", "any_questions"],
    "bored": ["short_activity", "pair_task", "stretch", "ask_question"],
    "distracted": ["ask_question", "any_questions", "short_activity"],
    "hard_topic": ["slow_down", "give_example", "any_questions", "simpler_words"],
    "not_fitting": ["short_break", "group_work", "ask_what_helps"],
    "low_interest": ["short_activity", "ask_question", "pair_task"],
    "good_moment": ["one_more_example", "ask_question", "keep_style"],
    "going_well": ["keep_style", "pair_task", "check_later"],
    "steady": ["check_later", "ask_question", "recap"],
}
STATE_MIN_PCT = {"confused": 15, "bored": 20, "distracted": 20}    # class % (estimated) before a state leads
REFRESH_SECONDS = 30
AFTER_SECONDS = 300                 # engagement 5 min before / 5 min after a tip answer


class AICoach:
    def __init__(self):
        self.lock = threading.Lock()
        self.scores = {}            # tip id -> learned score for this teacher (set at lesson start)
        self.reset(None)

    def reset(self, session_start, scores=None):
        with self.lock:
            self.session_start = session_start
            self.panel = None
            self.last_update = float("-inf")
            self.recent_main = []           # main tips of the last updates (variety)
            self.pending = []               # tip answers waiting for their "5 min after" number
            self.results = []               # finished answers (the engine saves them)
            if scores is not None:
                self.scores = dict(scores)

    # ---------------- every second (engine), work only every 30 s ----------------

    def update(self, now, timeline, activity="lecture", force=False):
        """Refreshes the panel every REFRESH_SECONDS (or at once with force=True, e.g. "Ask now")."""
        with self.lock:
            self._finish_pending(now, timeline)
            if self.session_start is None or (not force and now - self.last_update < REFRESH_SECONDS):
                return self.panel
            self.last_update = now
            self.panel = self._build(now, timeline, activity)
            return self.panel

    def _build(self, now, timeline, activity):
        details = f9_answer.build(timeline, now)
        recent = f9_answer.records_between(timeline, now, 0, 60)
        states = learning_states.class_pct(recent)
        base = {"time": now, "clock": time.strftime("%H:%M:%S", time.localtime(now)), "states": states,
                "faces": details["faces"], "activity": activity}
        if details["too_little"]:
            return {**base, "too_little": True, "text": details["too_little_text"], "level": None, "mix": [],
                    "main": None, "extras": []}
        engagement = average(timeline, "engagement_pct", now, 0, 60)
        before = average(timeline, "engagement_pct", now, 240, 300)
        change = engagement - before if (engagement is not None and before is not None) else None
        level = level_for(engagement, change, average(timeline, "low_share_pct", now, 0, 60) or 0)
        situations = self.situations(states, details["rule"])
        main, extras = self.choose(situations)
        self.recent_main = (self.recent_main + [main])[-2:]
        return {**base, "too_little": False, "level": level, "engagement": round(engagement),
                "change": round(change) if change is not None else None, "mix": details["mix"],
                "head": details.get("head") or {}, "situation": situations[0], "meaning": details["meaning"],
                "main": self.tip(main), "extras": [self.tip(t) for t in extras]}

    @staticmethod
    def situations(states, f9_rule):
        """Fitting situations, most important first: learning states above their limit (biggest first),
        then the F9 emotion rule, always ending with 'steady'."""
        found = []
        if states:
            above = [s for s in ("confused", "bored", "distracted") if states.get(s, 0) >= STATE_MIN_PCT[s]]
            found += sorted(above, key=lambda s: -states[s])
        if f9_rule and f9_rule not in found:
            found.append(f9_rule)
        if "steady" not in found:
            found.append("steady")
        return found

    def choose(self, situations):
        """1 main tip + 2 extra tips. Main: the best-fitting tip of the first situation, learned scores first;
        the main tip of the last 2 updates is skipped when another tip fits (variety)."""
        first = SITUATIONS[situations[0]]
        ranked = sorted(first, key=lambda t: (-self.scores.get(t, 0), first.index(t)))
        fresh = [t for t in ranked if t not in self.recent_main]
        main = (fresh or ranked)[0]
        extras = []
        for name in situations:                             # other fitting situations first, then the rest
            for t in SITUATIONS[name]:
                if t != main and t not in extras and len(extras) < 2:
                    extras.append(t)
        return main, extras

    @staticmethod
    def tip(tip_id):
        kind, text = TIPS[tip_id]
        return {"id": tip_id, "type": kind, "text": text}

    # ---------------- 👍 / 👎 ----------------

    def feedback(self, now, timeline, tip_id, answer):
        """Saves an answer for a shown tip. Returns the record (numbers + words from a fixed list) or None."""
        if tip_id not in TIPS or answer not in ("useful", "not_useful"):
            return None
        with self.lock:
            panel = self.panel or {}
            before = average(timeline, "engagement_pct", now, 0, AFTER_SECONDS)
            record = {"time": now, "tip_id": tip_id, "tip_type": TIPS[tip_id][0], "answer": answer,
                      "situation": panel.get("situation"), "level": panel.get("level"),
                      "engagement_before": round(before, 1) if before is not None else None,
                      "engagement_after": None}
            self.pending.append(record)
            self.scores[tip_id] = self.scores.get(tip_id, 0) + (1 if answer == "useful" else -1)
            return dict(record)

    def _finish_pending(self, now, timeline):
        for record in [r for r in self.pending if now - r["time"] >= AFTER_SECONDS]:
            self.pending.remove(record)
            after = average(timeline, "engagement_pct", now, 0, 60)
            record["engagement_after"] = round(after, 1) if after is not None else None
            if (record["answer"] == "useful" and after is not None and record["engagement_before"] is not None
                    and after >= record["engagement_before"] + config.COACH_BETTER_POINTS):
                self.scores[record["tip_id"]] = self.scores.get(record["tip_id"], 0) + 0.5   # useful AND better after
            self.results.append(record)

    def take_results(self):
        with self.lock:
            results, self.results = self.results, []
        return results

    def snapshot(self):
        with self.lock:
            return dict(self.panel) if self.panel else None
