# ============================================================
# SMART CLASSROOM - Critical emotion capture: what the reports count (Step 6)
#
# Only while the feature is switched on (off = every report exactly as before):
#   - a class alert that the lecturer REJECTED (all its answered captures were "No, wrong")
#     is not counted any more: Alerts page KPIs + table, weekly report (page, PDF, CSV), lesson list
#   - "Accepted cases" = captures the lecturer answered "Yes, correct" - the only cases that count
#   - a box: captured X · reviewed Y · accepted Z · rejected W · not reviewed V, and the
#     lecturer-confirmed precision = accepted / reviewed (overall and per emotion)
# Numbers only: no photo ever goes into a report, PDF or CSV.
# ============================================================

from core import capture_rules
from web import capture_store


def on():
    return capture_rules.is_enabled()


def rejected_alerts(lesson_id):
    """The alert numbers of a lesson that the lecturer rejected."""
    return {number for number, verdict in capture_store.alert_reviews(lesson_id).items() if verdict == "rejected"}


def counted_alerts(lesson_id, alerts_count):
    """How many alerts of a lesson still count (all of them while the feature is off)."""
    return alerts_count - len(rejected_alerts(lesson_id)) if on() else alerts_count


def review_box(lesson_ids=None, teacher_id=None):
    """The numbers for the box (None while the feature is off)."""
    return capture_store.review_stats(teacher_id=teacher_id, lesson_ids=lesson_ids) if on() else None
