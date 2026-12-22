# ============================================================
# SMART CLASSROOM - AI Model Supervisor (Health page, admin only)
#
# Counts how well my CNN can work right now: for every face read (each time the CNN runs for a face)
#   - skipped: too dark / blurred / too small      - Far (small face, half weight)
#   - side face (shown with "?")                   - low confidence (top emotion < 50%)
#   - do v3 and v6-arch give the same emotion?     - which of the 7 emotions
# Numbers only, in memory only (per second, last 10 minutes + the whole lesson), cleared at every new lesson.
# It ONLY shows and warns - it never changes a setting or a result by itself.
# ============================================================

import threading
import time
from collections import Counter, deque

import config
from core.engagement import EMOTIONS

WINDOW_SECONDS = 600             # "last 10 minutes"
KEYS = ("reads", "dark", "blurry", "small", "far", "side", "used", "low_conf", "compared", "agree")

# Warnings: (number, limit, warning key). Simple rules, shown when the share is at or above the limit.
# The page shows the text of each key in the chosen language (health.warn_<key>, tools/translations/add_health_texts.py):
#   dark "Light is too low: turn on the lights or open the curtains."  blurry  small  far  side  unsure
#   disagree (v3 and v6-arch often disagree)  one_emotion (almost all reads are one emotion)
WARNINGS = (
    ("dark_pct", 20, "dark"),
    ("blurry_pct", 20, "blurry"),
    ("small_pct", 30, "small"),
    ("far_pct", 40, "far"),
    ("side_pct", 30, "side"),
    ("low_conf_pct", 40, "unsure"),
)
DISAGREE_LIMIT = 50              # v3 and v6-arch agree on less than 50% of the reads
ONE_EMOTION_LIMIT = 70           # one emotion is 70% or more of all reads


class ModelSupervisor:
    def __init__(self):
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        """New lesson: everything starts at 0."""
        with getattr(self, "lock", threading.Lock()):
            self.seconds = deque()                 # (second, Counter) for the last 10 minutes
            self.lesson = Counter()
            self.lesson_emotions = Counter()

    def add_read(self, skipped=None, far=False, side=False, probs=None, pair=None, now=None):
        """One face read. skipped = "dark" / "blurry" / "small" or None. probs = the probabilities used (7 numbers,
        None = no emotion used). pair = (v3's own answer, v6-arch's own answer), None when only one model runs."""
        now = int(now if now is not None else time.time())
        counts, emotion = Counter(reads=1), None
        if skipped:
            counts[skipped] += 1
        if far:
            counts["far"] += 1
        if side:
            counts["side"] += 1
        if not skipped and probs is not None:
            best = max(range(len(probs)), key=lambda i: probs[i])
            emotion = EMOTIONS[best]
            counts["used"] += 1
            counts["low_conf"] += int(probs[best] < config.SUPERVISOR_LOW_CONFIDENCE)
            if pair is not None:
                first, second = (max(range(len(p)), key=lambda i: p[i]) for p in pair)
                counts["compared"] += 1
                counts["agree"] += int(first == second)
        with self.lock:
            if not self.seconds or self.seconds[-1][0] != now:
                self.seconds.append((now, Counter()))
            while self.seconds and self.seconds[0][0] <= now - WINDOW_SECONDS:
                self.seconds.popleft()
            bucket = self.seconds[-1][1]
            bucket.update(counts)
            self.lesson.update(counts)
            if emotion:
                bucket["emotion:" + emotion] += 1
                self.lesson_emotions[emotion] += 1

    def summary(self, now=None):
        """{"lesson": {...}, "last_10_min": {...}} - percentages + emotion mix + warnings."""
        now = now if now is not None else time.time()
        with self.lock:
            recent, recent_emotions = Counter(), Counter()
            for second, bucket in self.seconds:
                if second > now - WINDOW_SECONDS:
                    for key, value in bucket.items():
                        if key.startswith("emotion:"):
                            recent_emotions[key[8:]] += value
                        else:
                            recent[key] += value
            lesson, lesson_emotions = Counter(self.lesson), Counter(self.lesson_emotions)
        return {"lesson": numbers(lesson, lesson_emotions), "last_10_min": numbers(recent, recent_emotions)}


def pct(part, whole):
    return round(100 * part / whole, 1) if whole else None


def numbers(c, emotions):
    reads, used = c["reads"], c["used"]
    out = {"reads": reads,
           "low_conf_pct": pct(c["low_conf"], used),
           "skipped_pct": pct(c["dark"] + c["blurry"] + c["small"], reads),
           "dark_pct": pct(c["dark"], reads), "blurry_pct": pct(c["blurry"], reads), "small_pct": pct(c["small"], reads),
           "far_pct": pct(c["far"], reads), "side_pct": pct(c["side"], reads),
           "agree_pct": pct(c["agree"], c["compared"]), "compared": c["compared"],
           "emotions": {e: pct(emotions[e], used) or 0.0 for e in EMOTIONS}}
    out["enough"] = reads >= config.SUPERVISOR_MIN_READS
    out["warnings"] = warnings(out) if out["enough"] else []
    return out


def warnings(n):
    """Simple rule-based warnings (keys; the page shows the text). Nothing is changed by them."""
    found = [warning for key, limit, warning in WARNINGS if (n.get(key) or 0) >= limit]
    if n["agree_pct"] is not None and n["compared"] >= config.SUPERVISOR_MIN_READS and n["agree_pct"] < DISAGREE_LIMIT:
        found.append("disagree")
    if max(n["emotions"].values()) >= ONE_EMOTION_LIMIT:
        found.append("one_emotion")
    return found
