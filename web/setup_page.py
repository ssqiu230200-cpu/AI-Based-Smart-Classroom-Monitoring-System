# ============================================================
# SMART CLASSROOM - "Setup" tab (2026-11-24): AI Model + Camera in ONE tab, with a small status box
#
#   status(engine, teacher_id)   the 4 essentials: camera connected? AI model running? database connected?
#                                last capture time (a teacher: their own captures; head of department: all)
#   model_summary()              only the important model facts: name / version, status, capture threshold,
#                                capture interval, accuracy (from results/*.json - measured, never made up)
#
# Numbers and yes / no only - never a picture. Built when the page is opened (no cost for the live system).
# ============================================================

from datetime import datetime, timezone

import config
from web import capture_store, model_page
from database import db

MODEL_NAMES = {"v3+v6b_tuned": "Own CNN v3 + v6b (tuned)", "v3+v6arch_tuned": "Own CNN v3 + v6-arch (tuned)",
               "v3+v4b": "Own CNN v3 + v4b"}


def database_ok():
    try:
        with db.connect() as connection:
            connection.execute("SELECT 1").fetchone()
        return True
    except Exception:
        return False


def last_capture(teacher_id=None):
    """The time of the newest capture (local clock text), or None. Only the time - never the photo."""
    sql = "SELECT MAX(captured_at) AS last FROM critical_captures" + (" WHERE teacher_id = ?" if teacher_id else "")
    try:
        with capture_store.connect() as connection:
            row = connection.execute(sql, (teacher_id,) if teacher_id else ()).fetchone()
    except Exception:
        return None
    if not row or not row["last"]:
        return None
    moment = datetime.strptime(row["last"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone()
    return moment.strftime("%d %b %Y · %H:%M")


def status(engine, teacher_id=None):
    """camera: True / False while a lesson runs, None = not in use (no lesson); model: "running" (lesson with the
    real camera), "loaded" (ready) or "off" (demo / not loaded); database: True / False; last_capture: text or None."""
    loaded = getattr(engine, "classifier", None) is not None and not engine.is_demo
    running = engine.running and not engine.is_demo
    return {"camera": bool(getattr(engine, "camera_connected", False)) if running else None,
            "model": "running" if loaded and engine.running else "loaded" if loaded else "off",
            "database": database_ok(), "last_capture": last_capture(teacher_id)}


def model_summary():
    """Name / version, capture threshold, capture interval and accuracy (FER+ and RAF-DB test, if measured)."""
    head = model_page.headline() if config.MODEL_MODE == "ensemble_pose" else {}
    return {"name": MODEL_NAMES.get(getattr(config, "LIVE_MODEL_SET", ""), model_page.mix_name()),
            "set": getattr(config, "LIVE_MODEL_SET", config.MODEL_MODE),
            "threshold": config.CAPTURE_MIN_CONFIDENCE,
            "interval": config.CAPTURE_FACE_COOLDOWN_SECONDS,
            "ferplus": (head.get("ferplus") or {}).get("accuracy"),
            "raf": (head.get("raf") or {}).get("accuracy")}
