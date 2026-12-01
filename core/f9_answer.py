# ============================================================
# SMART CLASSROOM - The stronger "Ask now · F9" answer (Part 1 C)
#
# When the teacher presses F9, the Coach still gives its level (Good / Watch / Act) and one
# action (core/coach.py). This file adds the details, made by simple rules from the class
# numbers of the last minutes (offline, no AI, nothing about one student):
#
#   mix          % of each of the 7 emotions in the last minute (estimated), biggest first
#   change       the biggest change compared with about 5 minutes ago ("sad + fear: 10% -> 30%")
#   meaning      what it may mean, in one simple sentence
#   tips         1 main tip + 2 extra tips, from the emotions AND the head direction
#   reliability  faces counted, and faces skipped (too dark / blurred, turned away, too far)
#   too_little   True when there is too little data to say much
# ============================================================

from core.engagement import EMOTIONS
from core.learning_states import class_pct

MIN_SECONDS = 10                    # at least 10 seconds with faces in the last minute
MIN_READS = 10                      # ... and at least 10 emotion reads (faces x seconds)

# Groups that are compared with 5 minutes ago (the biggest change is shown)
GROUPS = {"sad + fear": ("sad", "fear"), "angry + disgust": ("angry", "disgust"),
          "neutral": ("neutral",), "happy": ("happy",), "surprise": ("surprise",)}

# Rules: (name, meaning, [main tip, extra tip, extra tip]) - checked in this order
RULES = {
    # Job 6: learning states (estimated, core/learning_states.py) come first when enough of the class shows them
    "confused": ("Some students may be confused (estimated).",
                 ["Give a concrete example.", "Repeat the main point in simpler words.", "Ask: \"Any questions?\""]),
    "bored": ("Some students may be bored (estimated).",
              ["Start a short activity.", "Give a 2-minute pair task.", "Ask everyone to stand up and stretch."]),
    "distracted": ("Some students seem distracted (estimated).",
                   ["Ask the class a short question.", "Ask: \"Any questions?\"", "Start a short activity."]),
    "hard_topic": ("The topic may be hard for some students.",
                   ["Slow down and give an example.", "Ask: \"Any questions?\"",
                    "Repeat the main point in simpler words."]),
    "not_fitting": ("Something may not fit for the class right now.",
                    ["Take a short break.", "Change the method, for example group work or a demo.",
                     "Ask the class what would help."]),
    "low_interest": ("Interest may be low: many faces look neutral and look away.",
                     ["Start a short activity.", "Ask the class a question.", "Start a short discussion."]),
    "good_moment": ("This may be a good moment: some students look surprised.",
                    ["Continue and explain more.", "Give one more example of this point.",
                     "Ask the class what surprised them."]),
    "going_well": ("The lesson seems to be going well.",
                   ["Keep the same style.", "Give the class a short task to use what they learned.",
                    "Check again in a few minutes."]),
    "steady": ("The class looks steady.",
               ["Keep going and check again in a few minutes.", "Ask a short question to keep attention.",
                "Move around the room for a moment."]),
}


def records_between(timeline, now, newest_age, oldest_age):
    return [r for r in timeline if r["total"] > 0 and newest_age <= now - r["time"] <= oldest_age]


def emotion_mix(records):
    """{emotion: % of the emotion reads} (estimated) and the number of reads, from per-second records."""
    counts = {e: 0 for e in EMOTIONS}
    for r in records:
        for emotion, count in r.get("emotion_counts", {}).items():
            counts[emotion] = counts.get(emotion, 0) + count
    reads = sum(counts.values())
    if not reads:
        return {}, 0
    return {e: 100 * counts[e] / reads for e in EMOTIONS}, reads


def head_shares(records):
    """{'facing'/'down'/'side': %} of the faces with a head direction, or {} (head direction off / Haar)."""
    totals = {}
    for r in records:
        for state, count in (r.get("head_counts") or {}).items():
            totals[state] = totals.get(state, 0) + count
    faces = sum(totals.values())
    return {s: 100 * c / faces for s, c in totals.items()} if faces else {}


def group_share(mix, emotions):
    return sum(mix.get(e, 0) for e in emotions)


def biggest_change(mix_now, mix_before):
    """(group name, % before, % now) of the group that changed most, or None without older data."""
    if not mix_before:
        return None
    name = max(GROUPS, key=lambda g: abs(group_share(mix_now, GROUPS[g]) - group_share(mix_before, GROUPS[g])))
    return name, group_share(mix_before, GROUPS[name]), group_share(mix_now, GROUPS[name])


STATE_MIN_PCT = {"confused": 15, "bored": 20, "distracted": 20}


def matching_rules(mix, mix_before, heads, states=None):
    """The rule names that fit now, most important first (always ends with 'steady').
    states: learning states as class % (estimated) - confused -> example, bored -> activity, distracted -> question."""
    sad_fear = group_share(mix, ("sad", "fear"))
    angry_disgust = group_share(mix, ("angry", "disgust"))
    angry_before = group_share(mix_before, ("angry", "disgust")) if mix_before else angry_disgust
    rules = []
    if states:
        above = [s for s in ("confused", "bored", "distracted") if states.get(s, 0) >= STATE_MIN_PCT[s]]
        rules += sorted(above, key=lambda s: -states[s])
    if sad_fear >= 25:
        rules.append("hard_topic")
    if angry_disgust >= 15 and angry_disgust - angry_before >= 8:
        rules.append("not_fitting")
    if mix.get("neutral", 0) >= 50 and heads.get("side", 0) >= 30:
        rules.append("low_interest")
    if mix.get("surprise", 0) >= 20:
        rules.append("good_moment")
    if mix.get("happy", 0) >= 40:
        rules.append("going_well")
    rules.append("steady")
    return rules


def pick_tips(rules):
    """1 main tip + 2 extra tips: the first tip of each fitting rule, then the main rule's other tips."""
    tips = []
    for name in rules:
        if RULES[name][1][0] not in tips:
            tips.append(RULES[name][1][0])
    for tip in RULES[rules[0]][1][1:]:
        if tip not in tips:
            tips.append(tip)
    return tips[0], tips[1:3]


def skipped_counts(records):
    """Average number of faces per second that gave no emotion: too dark / blurred, turned away, too small."""
    seconds = len(records) or 1
    average = lambda key: round(sum(r.get(key) or 0 for r in records) / seconds)
    turned = max(0, average("not_readable") - average("too_small"))
    return {"dark": average("low_quality"), "turned": turned, "far": average("too_small")}


def build(timeline, now):
    """The F9 details (numbers + English sentences; the page translates the sentences)."""
    recent = records_between(timeline, now, 0, 60)
    mix, reads = emotion_mix(recent)
    states = class_pct(recent)                       # learning states (estimated class %), None without data
    faces = round(sum(r["total"] for r in recent) / len(recent)) if recent else 0
    skipped = skipped_counts(recent)
    reliability = (f"Estimated from {faces} faces in the last minute. Skipped: {skipped['dark']} too dark or "
                   f"blurred, {skipped['turned']} turned away, {skipped['far']} too far.")
    if len(recent) < MIN_SECONDS or reads < MIN_READS:
        return {"too_little": True, "mix": [], "change": None, "meaning": "",
                "too_little_text": "Too little data yet: wait about one minute with the class in view.",
                "main_tip": "", "extra_tips": [], "reliability": reliability, "faces": faces, "skipped": skipped,
                "states": states, "rule": None}

    mix_before, _ = emotion_mix(records_between(timeline, now, 240, 360))
    heads = head_shares(recent)
    rules = matching_rules(mix, mix_before, heads, states)
    main_tip, extra_tips = pick_tips(rules)
    change = biggest_change(mix, mix_before)
    change_text = (f"{change[0]}: {round(change[1])}% → {round(change[2])}% (compared with about 5 minutes ago)"
                   if change else "No numbers from about 5 minutes ago yet.")
    return {
        "too_little": False,
        "mix": [{"emotion": e, "pct": round(p, 1)} for e, p in sorted(mix.items(), key=lambda kv: -kv[1])],
        "change": {"group": change[0], "before": round(change[1]), "now": round(change[2])} if change else None,
        "change_text": change_text,
        "head": {s: round(p) for s, p in heads.items()},
        "rule": rules[0],
        "meaning": RULES[rules[0]][0],
        "main_tip": main_tip,
        "extra_tips": extra_tips,
        "reliability": reliability,
        "faces": faces,
        "skipped": skipped,
        "states": states,
    }
