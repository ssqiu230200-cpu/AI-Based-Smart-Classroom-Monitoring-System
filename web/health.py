# ============================================================
# SMART CLASSROOM - Health page numbers (admin only, the page asks every 5 s)
# Cheap: a few numbers from psutil, the engine and two file dates - no extra camera or model work.
# Status: Green / Yellow / Red with a one-line reason (simple rules, nothing changes by itself).
# ============================================================

import glob
import os
import time

import psutil

import config
from web import capture_store, db

PROCESS = psutil.Process()
PROCESS.cpu_percent(None)                    # the first call only starts the measurement
psutil.cpu_percent(None)
BACKUP_FOLDER = os.path.join(os.path.dirname(config.BASE_DIR), "SmartClassroomProject_backups")
BACKUP_OLD_DAYS = 7


def last_backup_time(folder=BACKUP_FOLDER):
    """Newest backup (zip of the project or copy of the database) in the backups folder, or None."""
    files = glob.glob(os.path.join(folder, "*.zip")) + glob.glob(os.path.join(folder, "*.db"))
    return max((os.path.getmtime(f) for f in files), default=None)


def database_mb():
    path = config.DATABASE_PATH
    size = sum(os.path.getsize(p) for p in (path, path + "-wal") if os.path.exists(p))
    return round(size / 1024 / 1024, 2)


def health_numbers(engine, now=None):
    now = now or time.time()
    snap_faces = len(engine.students)
    memory = psutil.virtual_memory()
    out = {
        "cpu_pct": round(psutil.cpu_percent(None), 1),
        "ram_used_pct": round(memory.percent, 1),
        "ram_app_mb": round(PROCESS.memory_info().rss / 1024 / 1024),
        "ram_total_gb": round(memory.total / 1024 ** 3, 1),
        "uptime_seconds": int(now - PROCESS.create_time()),
        "lesson_running": bool(engine.running),
        "camera_connected": bool(engine.camera_connected) if engine.running else None,
        "camera_name": engine.camera_name,
        "resolution": engine.resolution,
        "camera_fps": round(engine.camera_fps_setting, 1) if getattr(engine, "camera_fps_setting", None) else None,
        "processing_fps": round(engine.fps, 1) if engine.running else None,
        "faces": snap_faces,
        "ms_per_face": round(engine.latency_ms / snap_faces, 1) if engine.running and snap_faces else None,
        "processing_ms": round(engine.latency_ms, 1) if engine.running else None,
        "delay_ms": round(getattr(engine, "delay_ms", 0.0), 0) if engine.running else None,
        "model_set": config.LIVE_MODEL_SET,
        "database_mb": database_mb(),
        "last_backup": last_backup_time(),
    }
    supervisor = getattr(engine, "supervisor", None)
    out["supervisor"] = supervisor.summary(now) if supervisor else None
    out["capture"] = {"yes_rates": capture_store.yes_rates(), "thresholds": capture_store.thresholds_now()}
    out["status"], out["reason"] = status(out, now)
    return out


def status(n, now):
    """("green" / "yellow" / "red", reason key). The worst problem wins. The page shows the text of the key
    (health.reason_<key>); a supervisor warning is given as "warn_<key>"."""
    running, fps = n["lesson_running"], n["processing_fps"]
    if running and n["camera_connected"] is False:
        return "red", "reason_camera"            # The camera is not connected: check the cable ...
    if n["cpu_pct"] >= 95:
        return "red", "reason_cpu_full"
    if n["ram_used_pct"] >= 95:
        return "red", "reason_ram_full"
    if running and fps is not None and 0 < fps < 2:
        return "red", "reason_very_slow"
    if n["cpu_pct"] >= 80:
        return "yellow", "reason_cpu_busy"
    if n["ram_used_pct"] >= 85:
        return "yellow", "reason_ram_busy"
    if running and fps is not None and 0 < fps < 4:
        return "yellow", "reason_slow"
    if running and (n["delay_ms"] or 0) > 1000:
        return "yellow", "reason_late"
    recent = (n["supervisor"] or {}).get("last_10_min") or {}
    if running and recent.get("warnings"):
        return "yellow", "warn_" + recent["warnings"][0]
    if n["last_backup"] is None or now - n["last_backup"] > BACKUP_OLD_DAYS * 86400:
        return "yellow", "reason_backup"
    return "green", "reason_ok" if running else "reason_ready"


def lan_info():
    """LAN mode for the Health page: switch saved, listening now, laptop address + QR code."""
    from flask import current_app
    from web import phone
    url = phone.dashboard_url()
    listening = bool(current_app.config.get("LAN_LISTENING"))
    return {"saved_on": db.get_lan_mode() or config.ALLOW_PHONE_ACCESS, "listening": listening,
            "url": url if listening else None,
            "qr": phone.qr_svg(url) if listening and url else None,
            "address": phone.laptop_address()}
