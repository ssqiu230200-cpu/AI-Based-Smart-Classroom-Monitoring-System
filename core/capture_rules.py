# ============================================================
# SMART CLASSROOM - Critical emotion capture: the rules (Step 1 of the capture feature)
#
#   Step 0 of my supervisor's plan: every emotion has a PRIORITY, "critical" or "normal".
#   Only critical emotions (sad, angry, fear, disgust) may ever be captured for lecturer review.
#   happy, surprise and neutral are NEVER captured, whatever config.py or the database says.
#
# This file only decides WHAT is allowed. It never touches the camera, a photo or the database.
# ============================================================

import config

CRITICAL, NORMAL = "critical", "normal"
LEVELS = (CRITICAL, NORMAL)
# Fixed by the system design: these emotions are never captured (not changeable anywhere)
NEVER_CAPTURE = ("happy", "surprise", "neutral")

# The settings the head of department may change, with the allowed range (min, max)
LIMITS = {
    "min_seconds": (3, 60),
    "min_confidence": (0.40, 0.95),
    "max_per_lesson": (1, 100),
    "size_px": (160, 320),
    "jpeg_quality": (50, 95),
    "min_face_px": (40, 200),
    "retention_days": (1, 7),            # never longer than 7 days (the privacy text promises this)
}
KB_PER_PHOTO = 15                        # about 10-20 KB for a 224 x 224 JPEG at quality 80

DEFAULT_CAPTURE_SETTINGS = {
    "min_seconds": config.CAPTURE_MIN_SECONDS,
    "min_confidence": config.CAPTURE_MIN_CONFIDENCE,
    "once_per_emotion": config.CAPTURE_ONCE_PER_EMOTION,
    "max_per_lesson": config.CAPTURE_MAX_PER_LESSON,
    "size_px": config.CAPTURE_SIZE_PX,
    "jpeg_quality": config.CAPTURE_JPEG_QUALITY,
    "min_face_px": config.CAPTURE_MIN_FACE_PX,
    "retention_days": config.RETENTION_DAYS,
}


def missing_package():
    """'cryptography' if the encryption library is not installed, else None.
    Photos must be encrypted before they are saved, so without it nothing may be captured."""
    try:
        from cryptography.fernet import Fernet  # noqa: F401
        return None
    except ImportError:
        return "cryptography"


def is_enabled():
    """True only when the feature is switched on in config.py AND encryption is available."""
    return bool(config.CAPTURE_CRITICAL) and missing_package() is None


def off_reason():
    """Why the feature is off although CAPTURE_CRITICAL is True (None when there is no problem)."""
    if config.CAPTURE_CRITICAL and missing_package():
        return "missing_cryptography"
    return None


def priority(saved=None):
    """{emotion: "critical" / "normal"} for the 7 emotions. `saved` (from the database, later)
    overrides config.EMOTION_PRIORITY, but the NEVER_CAPTURE emotions always stay normal."""
    levels = dict(config.EMOTION_PRIORITY)
    levels.update({e: level for e, level in (saved or {}).items() if e in levels and level in LEVELS})
    for emotion in NEVER_CAPTURE:
        levels[emotion] = NORMAL
    return levels


def is_critical(emotion, saved=None):
    """May this emotion be captured? Always False for happy / surprise / neutral."""
    return emotion not in NEVER_CAPTURE and priority(saved).get(emotion) == CRITICAL


def above_limit(confidence, limit=None):
    """THE capture condition (student, 2026-11-24): the confidence must be ABOVE the limit
    (default config.CAPTURE_MIN_CONFIDENCE = 0.55) - exactly 0.55 is not enough."""
    return confidence > (config.CAPTURE_MIN_CONFIDENCE if limit is None else limit)


def severity_for(confidence):
    """1 = possible, 2 = clear, 3 = strong. The Review page shows the most severe captures first."""
    return 3 if confidence >= 0.85 else 2 if confidence >= 0.70 else 1


def check_priority(data):
    """Checks the priority sent from the Settings page: {emotion: "critical"/"normal"}.
    Returns (levels, None) or (None, error). happy / surprise / neutral can never be critical."""
    if not isinstance(data, dict) or set(data) != set(config.EMOTION_PRIORITY):
        return None, "Choose critical or normal for every emotion."
    if any(level not in LEVELS for level in data.values()):
        return None, "Choose critical or normal for every emotion."
    if any(data[e] == CRITICAL for e in NEVER_CAPTURE):
        return None, "Happy, surprise and neutral are always normal."
    return dict(data), None


def check_capture_settings(data):
    """Checks the values sent from the Settings page. Returns (settings, None) or (None, error)."""
    settings = {}
    try:
        for name, (low, high) in LIMITS.items():
            kind = float if isinstance(low, float) else int
            value = kind(data[name])
            if not low <= value <= high:
                return None, "Some capture settings are outside the allowed range."
            settings[name] = round(value, 2) if kind is float else value
        settings["once_per_emotion"] = bool(data["once_per_emotion"])
    except (KeyError, TypeError, ValueError):
        return None, "Some capture settings are outside the allowed range."
    return settings, None
