# ============================================================
# SMART CLASSROOM - Teaching mode: the Coach (decides WHEN and HOW OFTEN)
#
# The teacher cannot watch the dashboard while teaching. The advisor / AI decides WHAT
# could help; the Coach decides WHEN to say it, so the teacher is not disturbed too often.
# The Coach makes no suggestions itself - it asks advisor.best_suggestion().
#
#   Message      When                                    Example
#   Urgent       an alert starts                         "Engagement 38% ▼. Try: ..."
#   Class check  every 10 min (config: 5 / 10 / 15 / 0)  "Last 10 min: 64% → 52% ▼. Try: ..."
#   Good news    engagement recovered after a tip        "Back to 61% ▲ — it worked."
#   On demand    the teacher presses F9                  latest status + one suggestion
#   Summary      Stop                                    the lesson summary (core/lesson_summary.py)
#
# Rules (all numbers in config.py):
#   - each message = level (Good / Watch / Act) + engagement % with arrow + ONE action + short why
#   - nothing automatic in the first 5 and the last 5 minutes of the lesson
#   - sound only for Watch / Act, at most 1 sound every 3 minutes; Good news is silent
#   - never the same tip twice in 10 minutes; "Quiet 15 min" button
#   - rest first on "signs of fatigue" (long without a break, falling for ~10 min, more
#     neutral/sad faces): max once every 20 minutes, never during a quiz or exam
# Works on class numbers only - never one student.
# ============================================================

import threading
import time

import config
from core import explain, f9_answer
from core.advisor import best_suggestion
from core.ai_assistant import TIPS_BY_ID, build_lesson_numbers

REST_TIPS = ("stretch_break", "water_break")       # tip ids from core/tips.json used as "rest"
NO_REST_ACTIVITIES = ("quiz", "exam")


def average(timeline, key, now, newest_age, oldest_age):
    """Average of a class number over records between newest_age and oldest_age seconds ago
    (only seconds with faces). None if there is no such record."""
    values = [r[key] for r in timeline if r["total"] > 0 and newest_age <= now - r["time"] <= oldest_age]
    return sum(values) / len(values) if values else None


def share(timeline, emotions, now, newest_age, oldest_age):
    """% of faces showing one of these emotions in that time window."""
    records = [r for r in timeline if r["total"] > 0 and newest_age <= now - r["time"] <= oldest_age]
    faces = sum(r["total"] for r in records)
    if not faces:
        return None
    return 100 * sum(r["emotion_counts"].get(e, 0) for r in records for e in emotions) / faces


def level_for(engagement, change, low_share):
    """Act = clearly low; Watch = going down or a bit low; Good = fine."""
    if low_share > config.ALERT_THRESHOLD or engagement < 40:
        return "Act"
    if (change is not None and change <= -8) or engagement < 55:
        return "Watch"
    return "Good"


def small_counts(timeline):
    """(engaged, faces) of the newest second with faces when the class is small (< SMALL_CLASS_FACES),
    else None. With 3-4 faces "3 of 4 students" is clearer and fairer than "75%"."""
    latest = next((r for r in reversed(timeline) if r["total"] > 0), None)
    if latest and latest["total"] < config.SMALL_CLASS_FACES:
        return latest["high"] + latest["medium"], latest["total"]
    return None


def arrow(change):
    if change is None:
        return ""
    return "▲" if change >= 3 else "▼" if change <= -3 else "→"


class Coach:
    def __init__(self):
        self.lock = threading.Lock()
        self.activity = "lecture"           # set by the dashboard: a key of config.ACTIVITIES
        self.working_tips = []              # tip ids that worked before for this teacher (set at lesson start)
        self.reset(None)

    def reset(self, session_start):
        """New lesson: forget everything."""
        with self.lock:
            self.session_start = session_start
            self.messages = []              # every message of this lesson (newest last)
            self.last_sound = float("-inf")
            self.last_check = session_start
            self.last_rest = float("-inf")  # last time a rest was suggested
            self.last_break = session_start # last break (lesson start or "Break taken")
            self.quiet_until = 0
            self.tip_times = {}             # tip_id -> last time the Coach suggested it
            self.seen_alerts = set()
            self.watching = None            # after a Watch/Act tip: {"time", "before", "tip_id"} (3-minute check)
            self.checks = []                # 3-minute check results not saved yet

    # ---------------- buttons ----------------

    def quiet(self, now, minutes=None):
        """'Quiet 15 min': no automatic messages and no sound for a while."""
        with self.lock:
            self.quiet_until = now + 60 * (minutes or config.COACH_QUIET_MINUTES)

    def resume(self):
        """End 'Quiet' early."""
        with self.lock:
            self.quiet_until = 0

    def mark_tried(self, tip_id):
        """'I'll try it' on the latest message: shown as 'Noted' on the dashboard."""
        with self.lock:
            if self.messages and self.messages[-1]["tip_id"] == tip_id:
                self.messages[-1]["answer"] = "tried"
            if self.watching and self.watching["tip_id"] == tip_id:
                self.watching["answer"] = "tried"          # saved with the 3-minute check

    def another(self, now, timeline, alerts, tried=()):
        """'Another idea': same situation, a different action (the shown tip is excluded for 10 min). Silent."""
        with self.lock:
            latest = self.messages[-1] if self.messages else None
            engagement = average(timeline, "engagement_pct", now, 0, 60)
            if latest is not None and latest["level"] is not None and engagement is not None:
                if latest["tip_id"]:
                    self.tip_times[latest["tip_id"]] = now
                message = self._advise("another", latest["level"], now, timeline, alerts, engagement, None, (), tried)
                message.update({"headline": latest["headline"], "arrow": latest["arrow"]})
                return message
        return self.ask(now, timeline, alerts, tried=tried)

    def break_taken(self, now):
        """'Break taken': the 'time without a break' starts again."""
        with self.lock:
            self.last_break = now
            self.last_rest = now

    # ---------------- every second (engine loop) ----------------

    def update(self, now, timeline, alerts, preferred=(), tried=()):
        """Returns a NEW message when the Coach decides to speak now, else None.
        timeline: per-second class records, alerts: AlertMonitor alerts,
        preferred: tips already shown for the current alert, tried: tip ids the teacher tried."""
        if not config.COACH or self.session_start is None:
            return None
        with self.lock:
            active = next((a for a in alerts if a.ended_at is None), None)
            new_alert = active is not None and active.number not in self.seen_alerts
            if active is not None:
                self.seen_alerts.add(active.number)
            engagement = average(timeline, "engagement_pct", now, 0, 60)
            if engagement is None:
                return None                                    # no faces: nothing to say
            low_share = average(timeline, "low_share_pct", now, 0, 60)
            speak = self._may_speak(now)                       # not in the first / last 5 min, Quiet, quiz, video

            if new_alert and speak:                            # 1. Urgent: an alert started
                before = average(timeline, "engagement_pct", now, 240, 300)
                change = engagement - before if before is not None else None
                return self._advise("urgent", "Act", now, timeline, alerts, engagement, change,
                                    preferred, tried)

            if config.COACH_AUTO_CHECK:                        # 2. 3 minutes after a Watch/Act message
                message = self._three_minute_check(now, timeline, alerts, engagement, low_share, tried, speak)
                if message:
                    return message
            elif speak:                                        # (check switched off: good news at any time)
                message = self._good_news(now, engagement, active)
                if message:
                    return message
            if not speak:
                return None

            minutes = config.COACH_CHECK_MINUTES               # 3. Class check every N minutes
            if self.activity in config.FEWER_MESSAGES_ACTIVITIES:
                minutes *= 2                                   # group work: fewer messages
            if minutes and now - self.last_check >= 60 * minutes:
                self.last_check = now
                before = average(timeline, "engagement_pct", now, 60 * minutes - 60, 60 * minutes)
                change = engagement - before if before is not None else None
                level = level_for(engagement, change, low_share)
                return self._advise("check", level, now, timeline, alerts, engagement, change,
                                    (), tried, before=before)
        return None

    def ask(self, now, timeline, alerts, preferred=(), tried=()):
        """F9 / on demand: the latest status + one suggestion. Always answers (also when quiet), silent.
        Part 1 C: + "details" (emotion mix, change vs 5 min ago, meaning, 1 + 2 tips, reliability)."""
        details = f9_answer.build(timeline, now)          # only class numbers; a few ms
        with self.lock:
            engagement = average(timeline, "engagement_pct", now, 0, 60)
            if engagement is None:
                message = {"kind": "on_demand", "level": None, "headline": "No faces in view yet",
                           "action": "Check that the camera can see the class.", "why": "", "tip_id": None,
                           "engagement": None, "arrow": "", "sound": False, "time": now,
                           "clock": time.strftime("%H:%M:%S", time.localtime(now)), "details": details}
                self.messages.append(message)
                return message
            before = average(timeline, "engagement_pct", now, 240, 300)
            change = engagement - before if before is not None else None
            level = level_for(engagement, change, average(timeline, "low_share_pct", now, 0, 60))
            message = self._advise("on_demand", level, now, timeline, alerts, engagement, change, preferred, tried)
            message["details"] = details
            if not details["too_little"]:
                # the F9 answer's main tip comes from the emotion + head direction rules (core/f9_answer.py);
                # it is not a tips.json tip, so there is no "I'll try it" (the 3-minute check still runs)
                message.update({"action": details["main_tip"], "why": details["meaning"], "tip_id": None})
                if self.watching and self.watching["time"] == now:
                    self.watching["tip_id"] = None
            return message

    # ---------------- rules ----------------

    def _three_minute_check(self, now, timeline, alerts, engagement, low_share, tried, speak):
        """3 minutes after every Watch/Act message - also when the teacher did not click:
        better -> Good news; not better -> a different tip. The numbers are saved (take_checks)."""
        watch = self.watching
        if not watch or now - watch["time"] < config.COACH_AUTO_CHECK_SECONDS:
            return None
        self.watching = None
        better = engagement >= watch["before"] + config.COACH_BETTER_POINTS
        self.checks.append({"time": now, "message_time": watch["time"], "tip_id": watch["tip_id"],
                            "answer": watch.get("answer", "none"), "engagement_before": round(watch["before"], 1),
                            "engagement_after": round(engagement, 1), "result": "better" if better else "not_better"})
        if not speak:
            return None                                        # saved, but no message now (quiet, quiz, ...)
        if better:
            return self._good_news_message(now, timeline, engagement, watch)
        change = engagement - watch["before"]
        level = level_for(engagement, change, low_share)
        if level == "Good":
            return None                                        # not much better, but fine: no need to disturb
        return self._advise("follow_up", level, now, timeline, alerts, engagement, change, (), tried,
                            before=watch["before"])

    def take_checks(self):
        """The 3-minute checks since the last call (the engine saves them: numbers + tip id + answer)."""
        with self.lock:
            checks, self.checks = self.checks, []
        return checks

    def _good_news_message(self, now, timeline, engagement, watch):
        counts = small_counts(timeline)
        headline = (f"Back to {counts[0]} of {counts[1]} students engaged ▲ — it worked" if counts
                    else f"Back to {round(engagement)}% ▲ — it worked")
        return self._store({
            "kind": "good", "level": "Good", "headline": headline, "action": "Keep this activity going.",
            "why": f"Engagement was {round(watch['before'])}% when you got the tip.",
            "tip_id": watch["tip_id"], "engagement": round(engagement), "arrow": "▲"}, now, sound=False)

    def _may_speak(self, now):
        if self.activity in config.QUIET_ACTIVITIES:
            return False                                       # quiz / exam or video: no messages
        minute = (now - self.session_start) / 60
        if minute < config.COACH_SILENT_START_MINUTES:
            return False
        if minute >= config.LESSON_LENGTH_MINUTES - config.COACH_SILENT_END_MINUTES:
            return False
        return now >= self.quiet_until

    def _good_news(self, now, engagement, active):
        watch = self.watching
        if not watch:
            return None
        if now - watch["time"] > 600:
            self.watching = None                               # 10 minutes later: stop waiting
            return None
        if now - watch["time"] >= 60 and active is None and \
                engagement >= watch["before"] + config.COACH_GOOD_NEWS_POINTS:
            self.watching = None
            return self._good_news_message(now, [], engagement, watch)
        return None

    def fatigue_signs(self, now, timeline):
        """'Signs of fatigue' (from emotions and time - not a diagnosis). Returns a short reason or None."""
        without_break = (now - self.last_break) / 60
        if without_break >= config.COACH_BREAK_AFTER_MINUTES:
            return f"Signs of fatigue: {round(without_break)} minutes without a break."
        span = 60 * config.COACH_FALLING_MINUTES
        e_now = average(timeline, "engagement_pct", now, 0, 60)
        e_mid = average(timeline, "engagement_pct", now, span / 2 - 30, span / 2 + 30)
        e_old = average(timeline, "engagement_pct", now, span - 30, span + 30)
        # Falling the whole time (the middle is clearly in between), not one sudden drop
        if None not in (e_now, e_mid, e_old) and e_old - e_now >= 10 and e_now + 3 <= e_mid <= e_old - 3:
            return (f"Signs of fatigue: engagement has been falling for about {config.COACH_FALLING_MINUTES} "
                    f"minutes ({round(e_old)}% → {round(e_now)}%).")
        tired_now = share(timeline, ("neutral", "sad"), now, 0, 300)
        tired_before = share(timeline, ("neutral", "sad"), now, 600, 900)
        if None not in (tired_now, tired_before) and tired_now - tired_before >= 15:
            return (f"Signs of fatigue: more faces look neutral or sad than 10 minutes ago "
                    f"({round(tired_before)}% → {round(tired_now)}%).")
        return None

    def _rest_allowed(self, now):
        return self.activity not in NO_REST_ACTIVITIES and \
            now - self.last_rest >= 60 * config.COACH_REST_GAP_MINUTES

    def _advise(self, kind, level, now, timeline, alerts, engagement, change, preferred, tried, before=None):
        """Builds the message: ONE action from the advisor (or a rest when students need it)."""
        exclude = {t for t, at in self.tip_times.items() if now - at < config.COACH_SAME_TIP_SECONDS}
        exclude |= set(tried)
        rest_ok = self._rest_allowed(now)
        if not rest_ok:
            exclude |= set(REST_TIPS)

        item = None
        fatigue = self.fatigue_signs(now, timeline) if level in ("Watch", "Act") and rest_ok else None
        if fatigue:
            rest = next((t for t in REST_TIPS if t not in exclude and t in TIPS_BY_ID), None)
            if rest:
                item = {"tip_id": rest, "action": TIPS_BY_ID[rest]["action"], "why": fatigue}
        if item is None and level == "Good" and kind == "check":
            item = {"tip_id": None, "action": "Keep going - the class is with you.",
                    "why": f"Engagement is {round(engagement)}% and not falling."}
        if item is None:
            names = [TIPS_BY_ID[t]["action"] for t in tried if t in TIPS_BY_ID]
            numbers = build_lesson_numbers(timeline, self.session_start, now, alerts, tips_tried=names)
            working = self.working_tips if config.COACH_PREFER_WORKING_TIPS else ()
            item = best_suggestion(numbers, exclude=exclude, preferred=preferred, working=working)
        if item is None:
            item = {"tip_id": None, "action": "Ask the class how they are doing.", "why": ""}

        if item["tip_id"]:
            self.tip_times[item["tip_id"]] = now
            if item["tip_id"] in REST_TIPS:
                self.last_rest = now
        if level in ("Watch", "Act") and item["tip_id"]:
            self.watching = {"time": now, "before": engagement, "tip_id": item["tip_id"]}

        e = round(engagement)
        trend = arrow(change) if arrow(change) != "→" else ""      # "64% → 64%" needs no extra arrow
        counts = small_counts(timeline)                            # small class: counts instead of %
        if counts:
            now_text = f"{counts[0]} of {counts[1]} students engaged"
            headline = {"check": f"Last {config.COACH_CHECK_MINUTES} min: now {now_text} {trend}",
                        "follow_up": f"3 min later: {now_text} {trend}"}.get(kind, f"{now_text} {arrow(change)}")
        elif kind == "check" and before is not None:
            headline = f"Last {config.COACH_CHECK_MINUTES} min: {round(before)}% → {e}% {trend}"
        elif kind == "follow_up":
            headline = f"3 min later: {round(before)}% → {e}% {trend}"
        else:
            headline = f"Engagement {e}% {arrow(change)}"
        headline = headline.strip()
        wants_sound = kind in ("urgent", "check", "follow_up") and level in ("Watch", "Act")
        message = {"kind": kind, "level": level, "headline": headline, "action": item["action"],
                   "why": item["why"], "tip_id": item["tip_id"], "engagement": e, "arrow": arrow(change)}
        if config.EXPLAIN_ALERTS and level in ("Watch", "Act"):
            # Explainable (upgrade Step B): the numbers behind this message, e.g. "58% looking away · sad rising"
            message["explain"] = explain.reason_numbers(timeline, now)
        return self._store(message, now, sound=wants_sound)

    def _store(self, message, now, sound):
        """Adds time + the sound decision (max 1 sound every 3 minutes) and keeps the message."""
        if sound and now - self.last_sound >= config.COACH_SOUND_GAP_SECONDS:
            self.last_sound = now
        else:
            sound = False
        message.update({"sound": sound, "time": now, "clock": time.strftime("%H:%M:%S", time.localtime(now))})
        self.messages.append(message)
        if message["kind"] not in ("on_demand", "another"):
            self.last_check = now          # any automatic message: the next class check is N minutes later
        return message

    # ---------------- for the dashboard ----------------

    def snapshot(self, now=None):
        now = time.time() if now is None else now
        with self.lock:
            return {
                "enabled": config.COACH,
                "latest": dict(self.messages[-1]) if self.messages else None,
                "recent": [dict(m) for m in reversed(self.messages[-10:])],
                "quiet_minutes_left": max(0, round((self.quiet_until - now) / 60)) if self.quiet_until > now else 0,
                "minutes_without_break": round((now - self.last_break) / 60) if self.last_break else None,
                "activity": self.activity,
            }
