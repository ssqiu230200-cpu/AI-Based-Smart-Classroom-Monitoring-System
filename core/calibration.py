# ============================================================
# SMART CLASSROOM - Learns from the lecturer (upgrade Step C): feedback calibration
#
# The critical emotion capture keeps a moment only when my CNN is sure enough (min_confidence, e.g. 60%).
# The lecturer then answers Yes (correct) or No (wrong) for each captured photo.
# From these answers (numbers only: the CNN's confidence + Yes/No) this file finds, for EACH critical
# emotion, the LOWEST confidence limit where at least 75% of the answers were Yes
# (lecturer-confirmed precision >= 0.75):
#
#   reviews of "fear":  conf 0.62 No, 0.64 No, 0.71 Yes, 0.75 No, 0.83 Yes, ...
#   limit 0.60 -> 52% Yes   limit 0.65 -> 61% Yes   limit 0.70 -> 78% Yes  <- chosen: 0.70
#
# Safety rules (numbers in config.py):
#   - nothing changes before an emotion has CALIBRATION_MIN_REVIEWS answers (e.g. 20)
#   - a limit is judged only if at least CALIBRATION_MIN_ABOVE answers are at or above it (e.g. 10)
#   - the limit never goes below the head of department's normal setting (there are no answers below it:
#     those moments were never captured) and never above CALIBRATION_MAX_THRESHOLD (e.g. 0.90)
#   - if no limit reaches 75%, the limit with the highest share of Yes (with enough answers) is used
# My CNN itself is NOT changed or retrained; only the capture rule learns.
# ============================================================

import config


def candidate_limits(base):
    """0.60, 0.65, ... up to the safe maximum (steps of CALIBRATION_STEP), starting at the normal setting."""
    limits, value = [], round(base, 2)
    while value <= config.CALIBRATION_MAX_THRESHOLD + 1e-9:
        limits.append(round(value, 2))
        value += config.CALIBRATION_STEP
    return limits or [round(base, 2)]


def precision_at(reviews, limit):
    """(share of Yes, number of answers) for the answers with confidence >= limit."""
    above = [accepted for confidence, accepted in reviews if confidence >= limit - 1e-9]
    return (sum(above) / len(above) if above else None), len(above)


def choose_limit(reviews, base):
    """reviews: list of (confidence 0-1, accepted True/False) for ONE emotion.
    Returns None while there are too few answers, else
    {"limit", "reviews", "precision" (at that limit, 0-1 or None), "reached" (True = 75% reached)}."""
    if len(reviews) < config.CALIBRATION_MIN_REVIEWS:
        return None
    best = None                                      # (precision, limit) of the best limit that could be judged
    for limit in candidate_limits(max(base, 0.0)):
        precision, count = precision_at(reviews, limit)
        if count < config.CALIBRATION_MIN_ABOVE:
            break                                    # too few answers left to judge a stricter limit
        if precision >= config.CALIBRATION_TARGET_PRECISION:
            return {"limit": limit, "reviews": len(reviews), "precision": round(precision, 3), "reached": True}
        if best is None or precision > best[0] + 1e-9:
            best = (precision, limit)
    # No limit reached 75%: the limit with the most Yes answers among those with enough answers to judge.
    # (Not simply the strictest one: with few answers above it, its share of Yes is only luck.)
    if best is None:                                 # not even the normal setting has enough answers
        return None
    return {"limit": best[1], "reviews": len(reviews), "precision": round(best[0], 3), "reached": False}
