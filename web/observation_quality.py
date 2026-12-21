# ============================================================
# SMART CLASSROOM - observation quality of one lesson (Phase 1, Dec 2026) - numbers only
#
# For lessons on the fixed per-second schedule (sessions.interval_seconds is set):
#   expected                 complete intervals of the lesson (sessions.expected_intervals)
#   recorded                 intervals with a GENUINE saved observation (records.interval_index, counted once)
#   recording_completeness   recorded / expected x 100
#   valid                    recorded intervals with quality 'valid'
#   valid_coverage           valid / expected x 100       (reported SEPARATELY from the completeness)
#   by_quality               valid / no_faces / insufficient / low_confidence counts
#   gaps_by_reason           camera_disconnected / stale / processing_delayed / write_failed / missing (intervals)
#   unexplained              expected intervals with neither a record nor a gap row
#   duplicates               intervals saved more than once (must be 0 - the unique key forbids it)
# Gaps are never counted as observations and never as 0 % engagement.
# Older lessons (no schedule) return None: their records cannot be checked this way.
# Shown nowhere on the dashboard yet (later page-improvement phase): used by the results and tools.
# ============================================================

from database import db
from database.migrations import GAP_REASONS, RECORD_QUALITIES


def lesson_quality(session_id):
    with db.connect() as c:
        session = c.execute("SELECT interval_seconds, expected_intervals, status FROM sessions WHERE id = ?",
                            (session_id,)).fetchone()
        if session is None or not session["interval_seconds"]:
            return None
        expected = session["expected_intervals"]
        rows = c.execute("SELECT interval_index, quality FROM records WHERE session_id = ? AND interval_index IS NOT NULL",
                         (session_id,)).fetchall()
        gaps = c.execute("SELECT first_interval, last_interval, reason FROM observation_gaps WHERE session_id = ?",
                         (session_id,)).fetchall()
    if expected is None:                                   # still running: up to the newest saved interval
        expected = max((r["interval_index"] for r in rows), default=-1) + 1
    inside = [r for r in rows if r["interval_index"] < expected]
    seen = {}
    for r in inside:
        seen[r["interval_index"]] = seen.get(r["interval_index"], 0) + 1
    by_quality = dict.fromkeys(RECORD_QUALITIES, 0)
    for r in {r["interval_index"]: r for r in inside}.values():
        if r["quality"] in by_quality:
            by_quality[r["quality"]] += 1
    gap_reasons = dict.fromkeys(GAP_REASONS, 0)
    explained = set()
    for g in gaps:
        span = set(range(g["first_interval"], min(g["last_interval"], expected - 1) + 1)) - set(seen) - explained
        gap_reasons[g["reason"]] += len(span)
        explained |= span
    recorded = len(seen)

    def pct(part):
        return round(100 * part / expected, 2) if expected else None
    return {"status": session["status"], "interval_seconds": session["interval_seconds"], "expected": expected,
            "recorded": recorded, "recording_completeness_pct": pct(recorded),
            "valid": by_quality["valid"], "valid_coverage_pct": pct(by_quality["valid"]),
            "by_quality": by_quality, "gaps_by_reason": gap_reasons,
            "unexplained": max(0, expected - recorded - len(explained)),
            "duplicates": sum(n - 1 for n in seen.values())}
