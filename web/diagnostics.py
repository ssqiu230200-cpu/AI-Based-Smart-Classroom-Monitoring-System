# ============================================================
# SMART CLASSROOM - System Health diagnostics: ONE place for every message, possible cause and action
#
# Each entry belongs to an existing System Health reason (web/health.py status rules) or AI Model Supervisor
# warning (core/model_supervisor.py) - the thresholds and severities are the existing ones, nothing new.
#   severity   red / yellow / green (the existing severity of that rule)
#   metric     which measured number it is about (key in /api/health)
#   evidence   True  = the system measured the cause itself (e.g. the camera sends no pictures)
#              False = the cause is only POSSIBLE: the page says "Possible cause", never states it as a fact
#   texts      translation keys (translations/*.json, page "diag"): short message, cause, action, details -
#              the texts themselves live ONLY in the language files (en / ckb / ms), written once
# Actions never stop or restart a running lesson ("after the lesson" where a restart would be needed).
# Written so it can later feed the AI Assistant (not built now).
# ============================================================

SEVERITY_ORDER = {"red": 0, "yellow": 1, "green": 2}

DIAGNOSTICS = {
    # ---- red ----
    "reason_camera": {"severity": "red", "metric": "camera_connected", "evidence": True},
    "reason_cpu_full": {"severity": "red", "metric": "cpu_pct", "evidence": True},
    "reason_ram_full": {"severity": "red", "metric": "ram_used_pct", "evidence": True},
    "reason_very_slow": {"severity": "red", "metric": "processing_fps", "evidence": True},
    # ---- yellow ----
    "reason_cpu_busy": {"severity": "yellow", "metric": "cpu_pct", "evidence": True},
    "reason_ram_busy": {"severity": "yellow", "metric": "ram_used_pct", "evidence": True},
    "reason_slow": {"severity": "yellow", "metric": "processing_fps", "evidence": True},
    "reason_late": {"severity": "yellow", "metric": "delay_ms", "evidence": True},
    "warn_dark": {"severity": "yellow", "metric": "supervisor.dark_pct", "evidence": False},
    "warn_blurry": {"severity": "yellow", "metric": "supervisor.blurry_pct", "evidence": False},
    "warn_small": {"severity": "yellow", "metric": "supervisor.small_pct", "evidence": False},
    "warn_far": {"severity": "yellow", "metric": "supervisor.far_pct", "evidence": False},
    "warn_side": {"severity": "yellow", "metric": "supervisor.side_pct", "evidence": False},
    "warn_unsure": {"severity": "yellow", "metric": "supervisor.low_conf_pct", "evidence": False},
    "warn_disagree": {"severity": "yellow", "metric": "supervisor.agree_pct", "evidence": False},
    "warn_one_emotion": {"severity": "yellow", "metric": "supervisor.emotions", "evidence": False},
    "reason_backup": {"severity": "yellow", "metric": "last_backup", "evidence": True},
    # ---- green ----
    "reason_ok": {"severity": "green", "metric": None, "evidence": True},
    "reason_ready": {"severity": "green", "metric": None, "evidence": True},
}

# The four text parts of each entry, as translation keys: diag.<name>_title / _cause / _action / _detail
PARTS = ("title", "cause", "action", "detail")


def text_keys(name):
    return {part: f"diag.{name}_{part}" for part in PARTS}


def entry(name):
    """One diagnostic with its translation keys (KeyError for an unknown name)."""
    info = DIAGNOSTICS[name]
    return {"key": name, **info, "texts": text_keys(name)}


def describe(name, lang="en"):
    """The four texts of one diagnostic in a language (English when a text is missing; green entries have no
    cause / action). For the server side, e.g. a later AI Assistant - the page uses the same keys in JavaScript."""
    from web import i18n
    out = {}
    for part, key in text_keys(name).items():
        text = i18n.raw(key, lang)
        out[part] = i18n.plain(key, lang) if text else ""
    return out


def issues(keys):
    """The diagnostics for these reason / warning keys, most severe first (the order inside a severity is kept:
    it is the existing rule order of web/health.py). Unknown keys are skipped."""
    found = [entry(k) for k in dict.fromkeys(keys) if k in DIAGNOSTICS]
    return sorted(found, key=lambda e: SEVERITY_ORDER[e["severity"]])
