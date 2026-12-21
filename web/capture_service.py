# ============================================================
# SMART CLASSROOM - Critical emotion capture: saving a capture (Step 3 of the capture feature)
#
#   camera loop (core/capture.py) -> face crop in memory -> save_capture() here:
#       1. checks again: feature on + "Students were informed" ticked for THIS lesson
#       2. JPEG in memory (never a file), quality from the Settings card
#       3. capture_store.add_capture: encrypted, status "pending", delete_after = now + retention days
#
# plan_for_lesson() is called by the dashboard when a lesson starts: it decides whether this lesson
# may capture at all (None = no capture).
#
# Step 3b - fast: the camera loop only puts the small crop into WORKER's queue (instant). A background
# thread does the JPEG, the encryption and the database write. If the queue is full, the NEWEST crop
# is dropped (the camera never waits). The queue lives in memory only.
# ============================================================

import queue
import threading
import time

import cv2

import config
from core import capture_rules
from web import capture_store
from database import db

QUEUE_SIZE = 8                 # a few crops at most wait in memory (usually 0-1)


def plan_for_lesson(class_allowed, is_demo, lecturer_chose=False):
    """The capture plan for the engine, or None: feature off (the head of department's main switch = the
    department has written consent), demo, capture not allowed for this class (the head of department's
    per-class switch), or the lecturer did not tick "Capture critical emotions in this lesson"."""
    if not capture_rules.is_enabled() or is_demo or not class_allowed or not lecturer_chose:
        return None
    plan = {"settings": db.get_capture_settings(), "priority": capture_store.get_priority()}
    # learned limit per emotion: upgrade Step C (FEEDBACK_CALIBRATION) or Part 2 (a "No" raises that emotion)
    if config.FEEDBACK_CALIBRATION or config.CAPTURE_LEARN_FROM_NO:
        limits = {e: row["new_limit"] for e, row in capture_store.learned_limits().items()}
        if limits or config.FEEDBACK_CALIBRATION:
            plan["limits"] = limits
    return plan


GATE_REASONS = {"department": "gate OFF: department switch", "class": "gate OFF: class not allowed",
                "lesson": "gate OFF: not chosen for this lesson", "demo": "demo mode: never captured"}


def gate_off(enabled, class_allowed, lecturer_chose, is_demo=False):
    """Part 2: which of the 3 gates is OFF (in this order), or None when all are ON:
    department switch (head of department) -> class allowed -> lecturer ticked it for this lesson."""
    if is_demo:
        return "demo"
    if not enabled:
        return "department"
    if not class_allowed:
        return "class"
    if not lecturer_chose:
        return "lesson"
    return None


def save_capture(lesson_id, teacher_id, class_id, capture):
    """Saves one capture from the camera loop. Returns the new id, or None if it may not be saved
    (2026-11-24: the reason is then printed and shown on Live Monitor - never silent)."""
    if not capture_rules.is_enabled():
        return WORKER.problem("not saved: capture is switched off")
    if not capture_store.capture_allowed(lesson_id):
        return WORKER.problem("not saved: capture is not allowed for this lesson or class")
    settings = db.get_capture_settings()
    ok, jpeg = cv2.imencode(".jpg", capture["crop"], [cv2.IMWRITE_JPEG_QUALITY, settings["jpeg_quality"]])
    if not ok:
        return WORKER.problem("not saved: the photo could not be made")
    WORKER.last_error = None
    return capture_store.add_capture(lesson_id, class_id, teacher_id, capture["anon_id"], capture["emotion"],
                                     capture["confidence"], capture_rules.severity_for(capture["confidence"]),
                                     jpeg.tobytes(), settings["retention_days"],
                                     alert_number=capture.get("alert_number"),
                                     probabilities=capture.get("probabilities"), position=capture.get("position"))


# ---------------- automatic clean-up: at every start + once a day (Step 5) ----------------

CLEANUP_EVERY_HOURS = 24


def run_cleanup():
    """Deletes the photos whose time is over (capture_store.cleanup) and prints the numbers - never a photo.
    Runs even when the feature is switched off, so no photo ever stays longer than RETENTION_DAYS."""
    try:
        result = capture_store.cleanup()
    except Exception as problem:                  # e.g. database busy: the next run tries again
        print(f"Capture clean-up failed: {type(problem).__name__}")
        return None
    if result["expired"] or result["auto_deleted"]:
        print(f"Capture clean-up: {result['expired']} not reviewed (expired) + "
              f"{result['auto_deleted']} accepted photos deleted after {config.RETENTION_DAYS} days.")
    return result


def start_daily_cleanup(every_seconds=None, stop=None):
    """A background thread that runs the clean-up once a day while the dashboard is open.
    stop (a threading.Event) ends the thread - used by the tests, the dashboard never stops it."""
    every_seconds = every_seconds or CLEANUP_EVERY_HOURS * 3600
    stop = stop or threading.Event()

    def loop():
        while not stop.wait(every_seconds):          # waits a day (returns at once when stopped)
            run_cleanup()
    thread = threading.Thread(target=loop, daemon=True, name="capture-cleanup")
    thread.start()
    return thread


class CaptureWorker:
    """One background thread that saves the captures, so the camera loop never waits for the disk."""

    def __init__(self, size=QUEUE_SIZE):
        self.queue = queue.Queue(maxsize=size)
        self.dropped = 0               # crops dropped because the queue was full
        self.thread = None
        self.last_error = None         # 2026-11-24: why the last capture could not be saved (Live Monitor), or None

    def problem(self, reason):
        """A capture that could not be saved: printed once per new reason and kept for the panel. Returns None."""
        if reason != self.last_error:
            print(f"Capture problem: {reason}", flush=True)
        self.last_error = reason
        return None

    def submit(self, lesson_id, teacher_id, class_id, capture):
        """Called from the camera loop: never blocks. Returns False if the crop was dropped."""
        if self.thread is None or not self.thread.is_alive():
            self.thread = threading.Thread(target=self._work, daemon=True)
            self.thread.start()
        try:
            self.queue.put_nowait((lesson_id, teacher_id, class_id, capture))
            return True
        except queue.Full:
            self.dropped += 1          # drop the newest: the camera must not slow down
            self.problem("not saved: too many photos at once (the computer is busy)")
            return False

    def _work(self):
        while True:
            job = self.queue.get()
            try:
                save_capture(*job)
            except Exception as problem:          # never stop the worker (e.g. database busy)
                self.problem(f"not saved: {type(problem).__name__}: {problem}")
            finally:
                job = None                         # the crop leaves memory
                self.queue.task_done()

    def wait(self):
        """Waits until every queued crop is saved (used by the tests and the FPS test)."""
        self.queue.join()


WORKER = CaptureWorker()
