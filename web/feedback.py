# ============================================================
# SMART CLASSROOM - "Report a problem" form (Settings & Help page)
# The choices a teacher can tick, and the quick fix shown after sending.
# ============================================================

# (code, text on the form, quick fix tip)
PROBLEMS = [
    ("camera", "Camera not detected",
     "Check the cable, close other apps that use the camera (Zoom, Teams), then press Test camera."),
    ("no_faces", "No faces found",
     "Improve the lighting and make sure students face the camera."),
    ("count_wrong", "Student count looks wrong",
     "Students far away or turned sideways may be missed. Move the camera closer or higher."),
    ("too_many_alerts", "Too many alerts",
     "Raise the threshold, or choose a longer trigger time, in Alert settings."),
    ("too_few_alerts", "Too few alerts",
     "Lower the threshold, or choose a shorter trigger time, in Alert settings."),
    ("emotions_wrong", "Emotions look wrong",
     "Try good light; very dark rooms, masks or hands on faces reduce accuracy."),
    ("slow", "Dashboard is slow or freezes",
     "Close other programs and browser tabs; only one dashboard window should be open."),
    ("other", "Other", "Thank you - we will read your description."),
]
PROBLEM_TEXT = {code: text for code, text, _ in PROBLEMS}
PROBLEM_TIP = {code: tip for code, _, tip in PROBLEMS}
SEVERITIES = ["Low", "Medium", "High"]


def check_feedback(data):
    """Checks the form. Returns (cleaned values, error message or None)."""
    problems = [p for p in data.get("problems", []) if p in PROBLEM_TEXT]
    other_text = str(data.get("other_text", "")).strip()[:500]
    details = str(data.get("details", "")).strip()[:2000]
    severity = data.get("severity") or "Medium"
    if not problems:
        return None, "Please tick at least one problem."
    if "other" in problems and not other_text:
        return None, "Please write your problem in the 'Other' box."
    if severity not in SEVERITIES:
        return None, "Please choose Low, Medium or High."
    return {"problems": problems, "other_text": other_text, "details": details, "severity": severity}, None


def tips_for(problems):
    return [{"problem": PROBLEM_TEXT[p], "tip": PROBLEM_TIP[p]} for p in problems if p in PROBLEM_TIP]
