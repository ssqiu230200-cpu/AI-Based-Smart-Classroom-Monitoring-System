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
from web import capture_store, diagnostics
from database import db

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
    out["capture"] = {"yes_rates": capture_store.yes_rates(), "thresholds": capture_store.thresholds_now(),
                      "learned": sorted(capture_store.learned_limits())}      # emotions with a learned limit now
    out["status"], out["reason"] = status(out, now)
    # System Health page (Dec 2026): every current problem (same rules as status(), worst first), short states for
    # the four cards, how old the live numbers are, and the last lesson's saved numbers when no lesson runs
    out["issues"] = all_issues(out, now)
    out["diagnostics"] = [{k: e[k] for k in ("key", "severity", "metric", "evidence")}
                          for e in diagnostics.issues(out["issues"])]
    out["states"] = card_states(out)
    out["measured_at"] = now
    out["live_age_s"] = live_age(engine)
    out["stale_after_s"] = 2 * config.HEALTH_REFRESH_SECONDS
    out["last_lesson"] = None if engine.running else last_lesson(engine)
    return out


def all_issues(n, now):
    """Every problem found now, with EXACTLY the rules and limits of status() (no new threshold), worst first.
    One metric gives one entry (e.g. CPU 97% = "fully busy" only, not also "busy"). status() is the first entry."""
    running, fps = n["lesson_running"], n["processing_fps"]
    found = []
    if running and n["camera_connected"] is False:
        found.append("reason_camera")
    if n["cpu_pct"] >= 95:
        found.append("reason_cpu_full")
    if n["ram_used_pct"] >= 95:
        found.append("reason_ram_full")
    if running and fps is not None and 0 < fps < 2:
        found.append("reason_very_slow")
    if 80 <= n["cpu_pct"] < 95:
        found.append("reason_cpu_busy")
    if 85 <= n["ram_used_pct"] < 95:
        found.append("reason_ram_busy")
    if running and fps is not None and 2 <= fps < 4:
        found.append("reason_slow")
    if running and (n["delay_ms"] or 0) > 1000:
        found.append("reason_late")
    recent = (n["supervisor"] or {}).get("last_10_min") or {}
    if running:
        found += ["warn_" + w for w in recent.get("warnings") or []]
    if n["last_backup"] is None or now - n["last_backup"] > BACKUP_OLD_DAYS * 86400:
        found.append("reason_backup")
    return found or ["reason_ok" if running else "reason_ready"]


def card_states(n):
    """Short state of each metric card, from the same limits as status(): normal / busy / full, slow / very_slow."""
    cpu = "full" if n["cpu_pct"] >= 95 else "busy" if n["cpu_pct"] >= 80 else "normal"
    ram = "full" if n["ram_used_pct"] >= 95 else "busy" if n["ram_used_pct"] >= 85 else "normal"
    if not n["lesson_running"]:
        camera = processing = "waiting"
    else:
        camera = "connected" if n["camera_connected"] else "not_connected"
        fps = n["processing_fps"]
        processing = ("very_slow" if fps is not None and 0 < fps < 2 else "slow" if fps is not None and 0 < fps < 4
                      else "late" if (n["delay_ms"] or 0) > 1000 else "normal")
    return {"cpu": cpu, "ram": ram, "camera": camera, "processing": processing}


def live_age(engine):
    """Seconds since the camera loop last published a result (running lesson only, else None). A large age means
    the shown camera / processing numbers are old (the loop stopped or hangs) - the page then says so."""
    clock = getattr(engine, "clock", None)
    last = getattr(clock, "last_publish", None) if clock is not None else None
    if not engine.running or last is None:
        return None
    return round(time.monotonic() - last, 1)


def last_lesson(engine):
    """No lesson running: the newest lesson, with only what was really measured. FPS and time per face are the
    engine's last measurements of THAT lesson (in memory, only if it ran since the dashboard started); CPU per
    lesson was never stored -> None ("Not available"). Nothing is worked out again or estimated."""
    from flask import current_app
    saver = current_app.config.get("SAVER")
    in_memory_id = getattr(saver, "session_id", None)
    lesson_id = in_memory_id
    if lesson_id is None:
        rows = db.list_sessions(limit=1)
        lesson_id = rows[0]["id"] if rows else None
    if lesson_id is None:
        return None
    session = db.get_session(lesson_id)
    if session is None or session["ended_at"] is None:
        return None
    measured = in_memory_id == lesson_id and engine.fps > 0
    faces = len(engine.students) if measured else 0
    return {"id": lesson_id, "started_at": session["started_at"], "ended_at": session["ended_at"],
            "minutes": round((session["ended_at"] - session["started_at"]) / 60, 1),
            "fps": round(engine.fps, 1) if measured else None,
            "processing_ms": round(engine.latency_ms, 1) if measured else None,
            "ms_per_face": round(engine.latency_ms / faces, 1) if measured and faces else None,
            "cpu_pct": None}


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
