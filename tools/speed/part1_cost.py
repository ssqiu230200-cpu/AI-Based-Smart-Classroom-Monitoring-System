# ============================================================
# SMART CLASSROOM - Part 1: how much time the NEW live work costs (no camera, simulated numbers)
#   - instant feedback check: once per second, on the last ~2.5 minutes of class records
#   - minute extras (head direction / Far share): once per minute
#   - the F9 answer: only when the teacher presses F9
#   python tools\speed\part1_cost.py
# ============================================================

import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from core import f9_answer                                      # noqa: E402
from core.engagement import EMOTIONS                             # noqa: E402
from core.instant_feedback import InstantFeedback               # noqa: E402
from web.history import minute_extras                            # noqa: E402

random.seed(1)
now = time.time()
timeline = []
for age in range(1000, -1, -1):                                  # ~16 minutes of a 25-face class
    counts = {e: random.randint(0, 6) for e in EMOTIONS}
    timeline.append({"time": now - age, "total": 25, "high": 8, "medium": 9, "low": 8, "engagement_pct": 52.0,
                     "low_share_pct": 32.0, "emotion_counts": counts, "far": 2, "low_quality": 1,
                     "head_counts": {"facing": 15, "down": 6, "side": 4}, "not_readable": 1, "too_small": 0})


def ms(work, repeat):
    start = time.perf_counter()
    for _ in range(repeat):
        work()
    return 1000 * (time.perf_counter() - start) / repeat


watch = InstantFeedback()
print(f"instant feedback check (every second): {ms(lambda: watch.update(now, timeline[-150:]), 2000):.3f} ms")
print(f"minute extras (every minute):          {ms(lambda: minute_extras(timeline[-60:]), 2000):.3f} ms")
print(f"F9 answer (only when pressed):         {ms(lambda: f9_answer.build(timeline, now), 500):.3f} ms")
