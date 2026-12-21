# ============================================================
# SMART CLASSROOM - Monitoring engine
# Runs the camera loop in a background thread, so the dashboard keeps
# working at the same time. The engine keeps ONLY:
#   - the latest numbers (students, class stats, alerts, 1 record per second)
#   - the latest picture as JPEG bytes in memory, for the live view
# Nothing is ever written to disk. The picture is dropped when the session stops.
# ============================================================

import contextlib
import os
import threading
import time
from datetime import datetime

import cv2

import config
from core.advisor import Advisor
from core.ai_assistant import SuggestionManager
from core.capture import CaptureWatcher
from core.coach import Coach
from core import explain, head_pose, learning_states
from core.ai_coach import AICoach
from core.learning_states import LearningStates
from core.instant_feedback import InstantFeedback
from core.model_supervisor import ModelSupervisor
from core.engagement import AlertMonitor, class_stats, confirm_step, student_state, update_student
from core.intervals import IntervalClock, record_quality
from core.quality import face_quality
from core.tracker import CentroidTracker

# Box colours per engagement level, same as the dashboard (OpenCV uses BGR order)
LEVEL_COLORS = {
    "High": (163, 212, 47),     # #2FD4A3 green-teal
    "Medium": (255, 164, 111),  # #6FA4FF blue
    "Low": (87, 138, 255),      # #FF8A57 orange
}
LABEL_TEXT_COLOR = (40, 18, 4)  # dark navy text on the bright label
NEUTRAL_COLOR = (245, 245, 245) # observer study: white boxes, no engagement colour
FONT = cv2.FONT_HERSHEY_SIMPLEX
STREAM_MAX_WIDTH = 960          # the live view is scaled down to save bandwidth

# Speed plan Step 2 (config.ONE_CAMERA_LOCK): only ONE part of the program uses the camera at a time -
# the lesson's camera loop, "Test camera" or the Camera setup check. (Off: no lock, as before.)
CAMERA_LOCK = threading.Lock()


@contextlib.contextmanager
def camera_free(wait=0.0):
    """with camera_free() as free: ... - free is False when another part is using the camera right now."""
    if not config.ONE_CAMERA_LOCK:
        yield True
        return
    got = CAMERA_LOCK.acquire(timeout=wait) if wait else CAMERA_LOCK.acquire(blocking=False)
    try:
        yield got
    finally:
        if got:
            CAMERA_LOCK.release()


class BaseEngine:
    """Shared by the camera engine and the demo: session start/stop,
    per-second statistics, alerts and the snapshot for the dashboard."""

    is_demo = False
    camera_name = "Camera"

    def __init__(self):
        self.lock = threading.Lock()   # the loop thread writes, the dashboard reads
        # v1.3.1 speed: the video streams sleep until the loop has a NEW picture (no 30 ms polling delay).
        # Same lock as above: a viewer only ever gets the picture the loop already made (never extra AI work).
        self.new_picture = threading.Condition(self.lock)
        self.thread = None
        self.running = False
        self.alert_monitor = AlertMonitor()
        self.advisor = Advisor()        # AI teaching assistant (core/advisor.py)
        self.alert_sound = config.ALERT_SOUND
        self.show_labels = True
        # Observer study (upgrade Step D): white boxes with the anonymous ID only, so the observers
        # do not see what the system thinks (no colour, no emotion) - switched on from the Observer page
        self.neutral_boxes = False
        self.class_name = config.CLASS_NAME
        self.session_start = None
        self.session_end = None
        # Optional function that is told about events, e.g. to save the numbers in the database:
        #   listener(event_name, data)
        #   events: session_started, record, alert_resolved, insight, session_stopped
        self.listener = None
        # Who is teaching which class in this session (set by the dashboard before start_session)
        self.session_meta = {"teacher_id": None, "class_id": None}
        # "What can I do?" suggestions during alerts (standard tips + online AI, core/ai_assistant.py)
        self.suggestions = SuggestionManager(self._tell)
        # Teaching mode: decides WHEN to show a message to the teacher (core/coach.py)
        self.coach = Coach()
        # Instant feedback (Part 1 B): a small banner at once when the class changes quickly
        self.instant = InstantFeedback()
        # Job 3 + 6: the always-on AI Coach panel (every 30 s) and the 3 estimated learning states
        self.ai_coach = AICoach()
        self.learning = LearningStates()
        self.activity = "lecture"      # Lecture / Group work / Quiz / Video (config.ACTIVITIES)
        self.discreet = config.DISCREET_MESSAGES
        # Critical emotion capture (core/capture.py). The dashboard sets capture_plan before start_session:
        # None = no capture (feature off, demo, or students not informed). Never used by the demo.
        self.capture_plan = None
        self.capture_watcher = CaptureWatcher()
        self.supervisor = ModelSupervisor()      # Health page: how well the CNN can work now (numbers only)
        self.camera_fps_setting = None           # what the camera says it delivers (Health page)
        self.started_at = time.time()
        # Step 2: two Start/Stop clicks at the same moment (e.g. two tabs) are handled one after the other
        self._session_lock = threading.Lock()
        self.clock = IntervalClock()             # Phase 1: the lesson's fixed per-second schedule
        self._clear_session()

    def _one_at_a_time(self):
        return self._session_lock if config.ONE_CAMERA_LOCK else contextlib.nullcontext()

    def _clear_session(self):
        self.students = []              # latest state of every student (see engagement.student_state)
        self.stats = class_stats([])
        self.timeline = []              # one record of class numbers per second
        self.jpeg = None                # latest annotated picture (JPEG bytes, memory only)
        self.fps = 0.0
        self.latency_ms = 0.0
        self.delay_ms = 0.0             # Step 2: age of the shown picture (camera -> result), smoothed
        self.camera_connected = False
        self.camera_error = None        # why the camera does not work (shown on the dashboard)
        self.resolution = None
        self.last_record_time = 0
        self.neutral_boxes = False      # every lesson starts with the normal coloured boxes
        self.alert_monitor.reset()
        self.advisor.reset()
        self.suggestions.reset()
        self.coach.reset(None)
        self.instant.reset()
        self.supervisor.reset()
        self.ai_coach.reset(None)
        self.learning.reset()

    # ---------------- session control ----------------

    def start_session(self):
        with self._one_at_a_time():
            self._start_session()

    def stop_session(self):
        with self._one_at_a_time():
            self._stop_session()

    def _start_session(self):
        if self.running:
            return
        with self.lock:
            self._clear_session()
            self.session_start = time.time()
            self.clock.start(time.monotonic(), self.session_start)     # interval 0 starts now (fixed schedule)
            self.session_end = None
            self.coach.reset(self.session_start)
            self.ai_coach.reset(self.session_start)       # keeps the teacher's learned tip scores (set by app.py)
            self.capture_watcher.reset(None if self.is_demo else self.capture_plan)
        self._tell("session_started", {"started_at": self.session_start, "class_name": self.class_name,
                                       "demo": self.is_demo, "interval_seconds": self.clock.interval,
                                       **self.session_meta})
        self.running = True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _stop_session(self):
        if not self.running:
            return
        self.running = False
        self.thread.join(timeout=5)
        with self.lock:
            self.session_end = time.time()
            self.jpeg = None            # privacy: drop the last picture
            self.camera_connected = False
            self.new_picture.notify_all()          # open video streams end at once
            alert = self.alert_monitor.active_alert
            if alert:
                alert.ended_at = self.session_end
        drift = self.clock.drift()
        expected, gaps = self.clock.finish(time.monotonic())
        for gap in gaps:                # the last seconds without a frame (e.g. camera lost before Stop)
            self._tell("gap", gap)
        if alert:
            self._tell("alert_resolved", alert_numbers(alert))
        self._tell("session_stopped", {"ended_at": self.session_end, "expected_intervals": expected,
                                       "interval_seconds": self.clock.interval, "drift": drift})

    def _tell(self, event, data):
        """Passes an event to the listener. A problem there (e.g. database busy)
        must never stop the camera loop, so errors are only printed."""
        if self.listener is None:
            return
        try:
            self.listener(event, data)
        except Exception as error:
            print(f"Could not handle event '{event}': {error}")

    def set_activity(self, activity):
        """Lecture / Group work / Quiz / Video, chosen next to Start/Stop (can change during the lesson)."""
        if activity not in config.ACTIVITIES:
            raise ValueError("Unknown activity")
        with self.lock:
            self.activity = activity
            self.coach.activity = activity

    def apply_settings(self, threshold=None, trigger_seconds=None, sound=None, show_labels=None, discreet=None):
        """Changes settings while running (used by the Settings page)."""
        with self.lock:
            if discreet is not None:
                self.discreet = discreet
            if threshold is not None:
                self.alert_monitor.threshold = threshold
            if trigger_seconds is not None:
                self.alert_monitor.trigger_seconds = trigger_seconds
            if sound is not None:
                self.alert_sound = sound
            if show_labels is not None:
                self.show_labels = show_labels

    def _run(self):
        """The loop that runs in the background thread (CameraEngine / DemoEngine)."""
        raise NotImplementedError

    # ---------------- called by the loop ----------------

    def _publish(self, students, jpeg, fps, latency_ms, resolution, observed=None):
        """Stores the newest results. Once per interval (1 s) it also saves the class
        numbers to the timeline and lets the alert monitor check them.
        observed: time.monotonic() when the camera took this frame (None = now).
        Phase 1 timer fix (core/intervals.py): the record of interval k is the first frame TAKEN inside
        interval k of the lesson's fixed schedule - no drift, no duplicate, an empty interval stays a gap."""
        now = time.time()
        published = time.monotonic()
        scheduled = self.clock.running              # a started lesson (tools/tests may publish without one)
        interval, gaps = (self.clock.observe(published if observed is None else observed, published) if scheduled
                          else (None, []))
        stats = class_stats(students)
        record = None
        new_insights = []
        with self.lock:
            self.students = students
            self.stats = stats
            self.jpeg = jpeg
            self.new_picture.notify_all()          # wake the video streams (viewers): a new picture is ready
            self.fps = fps
            self.latency_ms = latency_ms
            self.resolution = resolution
            self.camera_connected = True
            if interval is not None or (not scheduled and now - self.last_record_time >= config.UPDATE_INTERVAL_SECONDS):
                self.last_record_time = now
                record = timeline_record(now, stats, self.activity)
                if interval is not None:
                    record["interval"] = interval
                    record["observed_at"] = round(self.clock.wall(published if observed is None else observed), 3)
                    record["quality"] = record_quality(stats, students)
                if learning_states.enabled() and any("head" in s for s in students):
                    record["states"] = self.learning.update(now, students, self.activity)   # Job 6 (estimated)
                self.timeline.append(record)
                if self.activity in config.QUIET_ACTIVITIES:
                    event = self.alert_monitor.pause(now)        # quiz / video: no alerts
                else:
                    event = self.alert_monitor.update(now, stats)
                # Explainable alerts: the reason is taken when the alert starts and at each new peak
                active = self.alert_monitor.active_alert
                if config.EXPLAIN_ALERTS and active and (event == "started" or active.peak_at == now):
                    active.explain = explain.reason_numbers(self.timeline, now)
                # The alert that is active now, or the one that just ended in this second
                alert = self.alert_monitor.alerts[-1] if event == "resolved" else self.alert_monitor.active_alert
                alert = alert_numbers(alert) if alert else None
                # The AI teaching assistant looks at the last minutes of the class
                new_insights = self.advisor.update(now, self.timeline)
                recent = list(self.timeline[-400:])              # last ~6 minutes, for the suggestions
                coach_timeline = list(self.timeline[-1000:])     # last ~16 minutes, for the Coach
                alerts = list(self.alert_monitor.alerts)
                activity = self.activity
        # Outside the lock, so saving can never slow down the dashboard
        for gap in gaps:                                     # intervals without any frame: reported, never filled
            self._tell("gap", gap)
        if record:
            self._tell("record", {"record": record, "alert": alert})
            instant = self.instant.update(now, coach_timeline[-150:], activity)   # last ~2.5 minutes
            if instant:
                self._tell("instant", instant)
            self.suggestions.update(now, recent, alerts, self.session_start)
            message = self.coach.update(now, coach_timeline, alerts, *self._coach_context())
            if message:
                self._tell("coach", message)
            for check in self.coach.take_checks():           # 3-minute checks: numbers + tip id + answer
                self._tell("coach_check", check)
            if config.AI_COACH_PANEL:                        # Job 3: refreshes itself every 30 s (a few ms)
                self.ai_coach.update(now, coach_timeline, activity)
                for result in self.ai_coach.take_results():  # 👍/👎 + engagement 5 min after
                    self._tell("coach_tip_after", result)
        for insight in new_insights:
            self._tell("insight", insight)

    def _coach_context(self):
        """Tips already shown for the current alert (AI or standard) and the tips the teacher tried."""
        shown = self.suggestions.snapshot()
        return (shown["items"] if shown else ()), list(self.suggestions.tried_ids)

    # ---------------- Coach buttons (dashboard) ----------------

    def coach_ask(self):
        """F9 / on demand: latest status + one suggestion."""
        with self.lock:
            timeline = list(self.timeline[-1000:])
            alerts = list(self.alert_monitor.alerts)
        if not self.running:
            return None
        message = self.coach.ask(time.time(), timeline, alerts, *self._coach_context())
        self._tell("coach", message)
        if config.AI_COACH_PANEL:            # F9 also refreshes the AI Coach panel at once
            self.ai_coach.update(time.time(), timeline, self.activity, force=True)
        return message

    def coach_another(self):
        """'Another idea': a different action for the same situation."""
        with self.lock:
            timeline = list(self.timeline[-1000:])
            alerts = list(self.alert_monitor.alerts)
        message = self.coach.another(time.time(), timeline, alerts, tried=list(self.suggestions.tried_ids))
        self._tell("coach", message)
        return message

    def coach_tried(self, tip_id):
        """'I'll try it' (= 'I tried this'): saved with engagement before and 3 minutes after."""
        ok = self.record_tip_feedback(tip_id, "tried")          # the tip is on the alert card
        if not ok:
            with self.lock:
                recent = list(self.timeline[-60:])
            ok = self.suggestions.record_coach_tip(tip_id, time.time(), recent)
        if ok:
            self.coach.mark_tried(tip_id)
        return ok

    def ai_coach_now(self):
        """'Ask now' on the AI Coach panel: the panel is rebuilt at once from the newest numbers."""
        with self.lock:
            timeline = list(self.timeline[-1000:])
        if not self.running:
            return None
        return self.ai_coach.update(time.time(), timeline, self.activity, force=True)

    def ai_coach_feedback(self, tip_id, answer):
        """👍 Useful / 👎 Not useful on an AI Coach tip: saved at once (engagement 5 min before), the
        engagement 5 min after is added later (event coach_tip_after). Returns the record or None."""
        with self.lock:
            timeline = list(self.timeline[-400:])
        record = self.ai_coach.feedback(time.time(), timeline, tip_id, answer)
        if record:
            self._tell("coach_tip_feedback", record)
        return record

    def coach_quiet(self):
        self.coach.quiet(time.time())

    def coach_resume(self):
        self.coach.resume()

    def coach_break_taken(self):
        self.coach.break_taken(time.time())

    def instant_mute(self, muted=True):
        """'Mute for this lesson' on the instant banner (Part 1 B). They are still saved as numbers."""
        self.instant.mute(muted)

    def tell_capture(self, emotion, moment=None):
        """Part 2: a capture happened -> instant banner "A negative emotion (sad) was captured at 10:42"."""
        instant = self.instant.capture_happened(moment or time.time(), emotion)
        if instant:
            self._tell("instant", instant)

    # ---------------- read by the dashboard ----------------

    def latest_jpeg(self):
        with self.lock:
            return self.jpeg

    def wait_for_jpeg(self, previous, timeout):
        """v1.3.1: waits (at most `timeout` s) until the camera loop has published a picture other than
        `previous`, then returns the newest one (or the same / None after the timeout or at Stop).
        Every viewer gets the SAME picture the loop already made - watching never runs detection or the CNN."""
        with self.new_picture:
            self.new_picture.wait_for(lambda: self.jpeg is not previous or not self.running, timeout)
            return self.jpeg

    def record_tip_feedback(self, tip_id, verdict):
        """'I tried this' / 'Not useful' from the dashboard. Returns False if that tip is not shown now."""
        with self.lock:
            recent = list(self.timeline[-60:])
        return self.suggestions.record_feedback(tip_id, verdict, time.time(), recent)

    def active_alert_count(self):
        """For the orange badge in the sidebar."""
        with self.lock:
            return sum(1 for alert in self.alert_monitor.alerts if alert.active)

    def snapshot(self):
        """Everything the Live Monitor needs, as plain numbers/text (ready for JSON)."""
        now = time.time()
        with self.lock:
            active = self.alert_monitor.active_alert
            return {
                "running": self.running,
                "demo": self.is_demo,
                "class_name": self.class_name,
                "session_start": clock(self.session_start, "%d %b %Y · %H:%M"),
                "session_end": clock(self.session_end, "%d %b %Y · %H:%M"),
                "camera": {
                    "name": self.camera_name,
                    "connected": self.camera_connected,
                    "error": self.camera_error,
                    "resolution": self.resolution,
                    "fps": round(self.fps, 1),
                    "delay_ms": round(self.delay_ms),        # Step 2: camera -> result (picture age)
                },
                "latency_ms": round(self.latency_ms, 1),
                "stats": {k: v for k, v in self.stats.items() if k != "low_emotion_counts"},
                "students": [public_student(s) for s in sorted(self.students, key=lambda s: s["id"])],
                "active_alert": alert_to_dict(active, now) if active else None,
                "alerts": [alert_to_dict(a, now) for a in self.alert_monitor.alerts],
                "history": minute_history(self.timeline),
                # "What can I do?" suggestions for the current alert (standard tips or AI)
                "suggestions": self.suggestions.snapshot(),
                # Teaching mode: the Coach's latest message (shown by the dashboard in Step 6)
                "coach": self.coach.snapshot(now),
                # Instant feedback (Part 1 B): the newest instant banner + "muted for this lesson"
                "instant": self.instant.snapshot(),
                # Job 3: the always-on AI Coach panel (None before the first 30 s refresh / no lesson)
                "ai_coach": self.ai_coach.snapshot() if config.AI_COACH_PANEL else None,
                # AI teaching assistant: what is true now + the last 10 insights of this session
                "insights": {
                    "current": list(self.advisor.current),
                    "recent": list(reversed(self.advisor.history[-10:])),
                },
                "activity": self.activity,
                "small_class": 0 < self.stats["total"] < config.SMALL_CLASS_FACES,
                "settings": {
                    "discreet": self.discreet,
                    "threshold": self.alert_monitor.threshold,
                    "trigger_seconds": self.alert_monitor.trigger_seconds,
                    "sound": self.alert_sound,
                    "show_labels": self.show_labels,
                },
            }

    def snapshot_template(self):
        """v1.4.0: the snapshot of a page with NO lesson (same keys, empty values) - what a head of department gets
        while a teacher's lesson is not shared. Nothing of the running lesson is in it."""
        empty = {**self.snapshot(), "running": False, "session_start": None, "session_end": None,
                 "stats": {k: v for k, v in class_stats([]).items() if k != "low_emotion_counts"},
                 "students": [], "active_alert": None, "alerts": [], "history": [], "suggestions": None,
                 "ai_coach": None, "insights": {"current": [], "recent": []}, "class_name": "",
                 "latency_ms": 0}
        empty["camera"] = {**empty["camera"], "connected": False, "fps": 0, "delay_ms": 0, "resolution": None}
        empty["coach"] = {**empty["coach"], "latest": None, "recent": []}
        empty["instant"] = {**empty["instant"], "latest": None, "count": 0}
        return empty

    def student_now(self, anon_id):
        """Observer study: the system's current answer for one anonymous student (or None if not in view)."""
        with self.lock:
            state = next((s for s in self.students if s["id"] == anon_id), None)
            return dict(state) if state else None

    def timeline_copy(self):
        """All per-second records of the session (for the Alerts page chart)."""
        with self.lock:
            return list(self.timeline)


class CameraEngine(BaseEngine):
    """The real system: camera (or video file) -> face detection -> tracking -> CNN -> engagement."""

    def __init__(self, source=config.CAMERA_SOURCE, detector=config.FACE_DETECTOR):
        super().__init__()
        # Imported here (not at the top) so demo mode never has to load TensorFlow
        from models.classifier import EmotionClassifier
        from models.detector import FaceDetector
        self.source = source            # camera number or video file path
        self.detector = FaceDetector(detector)
        self.classifier = EmotionClassifier()
        self.tracker = CentroidTracker()

    @property
    def camera_index(self):
        return self.source

    @property
    def is_video(self):
        return isinstance(self.source, str)

    @property
    def camera_name(self):
        return f"Video: {os.path.basename(self.source)}" if self.is_video else f"Camera {self.source}"

    def set_source(self, source):
        """Switches to another camera or video (restarts the session if it is running)."""
        was_running = self.running
        self.stop_session()
        self.source = source
        if was_running:
            self.start_session()

    set_camera = set_source             # older name, used by the Settings page

    def _open_camera(self):
        camera = open_camera(self.source)
        if not camera.isOpened():
            with self.lock:
                self.camera_error = (f"Cannot open {self.camera_name}. Check it is connected and not used by "
                                     "another app, or choose a video file / demo mode in Settings.")
        elif config.CAPTURE_THREAD and not self.is_video:
            # Step 2: a reader thread keeps only the newest picture (a video file is played in order, as before)
            from core.camera_reader import LatestFrameReader
            camera = LatestFrameReader(camera)
        self._camera = camera                      # closed by _run even if the loop stops with an error
        return camera

    def _run(self):
        # Step 2: the lesson uses the camera alone (waits up to 10 s for a running Test camera / setup check)
        with camera_free(wait=10) as free:
            if not free:
                with self.lock:
                    self.camera_error = "The camera is being tested right now. Please try again in a few seconds."
                return
            try:
                self._run_camera()
            finally:
                # also after an error: close the camera (and its reader thread), so it is free again
                camera, self._camera = getattr(self, "_camera", None), None
                if camera is not None:
                    camera.release()

    def _run_camera(self):
        self.tracker.reset()            # anonymous IDs start again at S01
        camera = self._open_camera()
        # (test / benchmark cameras made from a picture have no .get - then simply unknown)
        self.camera_fps_setting = (camera.get(cv2.CAP_PROP_FPS) or None) if hasattr(camera, "get") else None
        frame_count = 0
        fps = 0.0
        latency_ms = 0.0
        previous = time.perf_counter()
        # A video file is played at its own speed (a camera delivers pictures in real time by itself)
        frame_time = 1 / (camera.get(cv2.CAP_PROP_FPS) or 25) if self.is_video else 0
        # Camera upgrade 3: lock exposure / white balance / focus once the camera has adjusted itself
        lock_at = time.monotonic() + config.LOCK_AFTER_SECONDS
        self.camera_locked = None                 # {setting: accepted by the camera?} once locked

        while self.running:
            if (config.LOCK_CAMERA_SETTINGS and not self.is_video and self.camera_locked is None
                    and time.monotonic() >= lock_at):
                self.camera_locked = lock_camera(camera)
            loop_start = time.perf_counter()
            ok, frame = camera.read()
            # when this picture came from the camera (reader thread: its arrival time; else: now)
            arrived = getattr(camera, "given_time", 0.0) or time.monotonic()
            if not ok and self.is_video and camera.isOpened():
                camera.set(cv2.CAP_PROP_POS_FRAMES, 0)          # end of the video: start again (loop)
                ok, frame = camera.read()
            if not ok:
                # Camera missing or busy: show "not connected" and try again in 2 seconds (never crash)
                self.clock.note("camera_disconnected")        # these seconds become a gap with this reason
                with self.lock:
                    self.camera_connected = False
                    if not self.camera_error:
                        self.camera_error = f"{self.camera_name} sends no pictures."
                camera.release()
                for _ in range(20):                               # 2 s, but stop at once if the session stops
                    if not self.running:
                        break
                    time.sleep(0.1)
                camera = self._open_camera()
                continue
            with self.lock:
                self.camera_error = None

            start = time.perf_counter()
            frame_count += 1
            faces = self.detector.detect(frame)
            points = self.detector.last_landmarks          # YuNet's 5 face points per face (None for Haar)
            tracks = self.tracker.update(faces)
            activity = self.activity
            if head_pose.enabled():                         # head direction from the same points (no new model)
                for track, face_points in zip(tracks, points):
                    head_pose.observe(track, face_points)

            # The CNN runs every N frames (and at once for a new student) to keep the video smooth
            hide_side = head_pose.hides_side_emotion()        # side faces: no emotion (old way) or "uncertain"
            if frame_count % config.PREDICT_EVERY_N_FRAMES == 0 or any(
                    not t.history and not (hide_side and t.side_now) and not head_pose.too_small(t) for t in tracks):
                aligned = points if config.FACE_ALIGNMENT else None
                yaws = [t.yaw_now for t in tracks]               # ensemble_pose: v3 / v4b weights by head turn
                answers = self.classifier.predict(frame, faces, aligned, yaws)
                parts = self.classifier.last_parts or (answers, answers)   # each model's own answer (v3 alone: itself)
                moment = time.time()
                if config.QUALITY_GATE:                          # Step H: too dark / blurry -> no emotion this time
                    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                for i, (track, probabilities) in enumerate(zip(tracks, answers)):
                    track.low_quality = face_quality(gray, track.box) if config.QUALITY_GATE else None
                    # my CNN was trained on frontal faces: a face turned far to the side gives no emotion
                    # ... and a face too small for my CNN (under MIN_FACE_SIZE_EMOTION) is counted with its head only
                    skip = ((hide_side and track.side_now) or head_pose.too_small(track)
                            or track.low_quality is not None)
                    if config.CONFIRM_GATE:
                        if skip:
                            track.confirm_runs, track.confirmed_emotion, track.confirmed_level = {}, None, None
                            track.confirm_smooth = None              # start the smoothed comparison again
                        else:
                            confirm_step(track, moment, parts[0][i], parts[1][i], probabilities)
                    update_student(track, None if skip else probabilities, activity, moment)
                    # AI Model Supervisor (Health page): numbers only, a few additions per face read
                    side = bool(head_pose.enabled() and track.side_now)
                    self.supervisor.add_read(
                        skipped=track.low_quality or ("small" if head_pose.too_small(track) else None),
                        far=head_pose.is_far(track), side=side, probs=None if skip else probabilities,
                        pair=(parts[0][i], parts[1][i]) if self.classifier.last_parts and not skip else None)

            # (stronger tracking: a face is counted only once it is confirmed as a student, not someone passing by)
            students = [student_state(t, activity) for t in self.tracker.tracks
                        if (t.history or t.head) and self.tracker.counted(t)]
            visible = {t.id for t in tracks}
            # Critical emotion capture: looks at each student separately, BEFORE the boxes are drawn,
            # and gets only small face crops (copies). Off unless the dashboard gave a capture_plan.
            if self.capture_watcher.active:
                # YuNet's 5 face points per student, to prefer a face that looks to the front
                face_points = {t.id: p for t, p in zip(tracks, points)}
                # "emotion not readable" and side faces ("Sad?", uncertain) are NEVER captured
                readable = [s for s in students if s["emotion"] and not s.get("side_emotion")]
                if config.CONFIRM_GATE:                  # Step H: only when both models agree, sure, for 2 s
                    readable = [s for s in readable if s.get("confirmed_emotion") == s["emotion"]]
                # Part 2: each face's newest CNN read (calibrated probabilities, its time, the head turn)
                reads = {t.id: {"time": getattr(t, "ema_time", None), "probs": t.history[-1],
                                "yaw": getattr(t, "yaw_now", None)}
                         for t in tracks if t.history}
                # 2026-11-24: a capture problem never stops the camera loop, and is never silent: the reason is
                # printed once and shown as a small error in the capture panel on Live Monitor
                try:
                    finished = self.capture_watcher.update(time.time(), readable, visible, frame,
                                                           self.activity, face_points, reads)
                    self.capture_watcher.error = None
                except Exception as problem:
                    finished = []
                    self.capture_watcher.fail(f"capture check failed: {type(problem).__name__}: {problem}")
                for capture in finished:
                    alert = self.alert_monitor.active_alert      # the class alert at this moment (if any)
                    capture["alert_number"] = alert.number if alert else None
                    self._tell("critical_capture", capture)     # only queued: saved by a background worker
                    self.tell_capture(capture["emotion"])        # instant banner "... was captured at 10:42"
            latency_ms = smooth(latency_ms, (time.perf_counter() - start) * 1000)

            for state in students:
                if state["id"] in visible:
                    draw_student(frame, state, self.show_labels, self.neutral_boxes)
            jpeg = encode_jpeg(frame)
            # frame is overwritten by the next camera.read() - it is never saved

            now = time.perf_counter()
            fps = smooth(fps, 1 / max(now - previous, 1e-6))
            previous = now
            height, width = frame.shape[:2]
            self.delay_ms = smooth(self.delay_ms, (time.monotonic() - arrived) * 1000)   # Step 2: picture age
            self._publish(students, jpeg, fps, latency_ms, f"{width}x{height}", observed=arrived)
            if frame_time:
                time.sleep(max(0, frame_time - (time.perf_counter() - loop_start)))

        if self.camera_locked:
            unlock_camera(camera)                 # automatic again for the next app / lesson
        camera.release()


# ---------------- helpers ----------------

def open_camera(source):
    """source = camera number (0, 1, ...) or the path of a video file."""
    if isinstance(source, str):
        return cv2.VideoCapture(source)                 # video file (read with FFmpeg)
    # DirectShow opens webcams much faster on Windows
    backend = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY
    size = [cv2.CAP_PROP_FRAME_WIDTH, config.FRAME_WIDTH, cv2.CAP_PROP_FRAME_HEIGHT, config.FRAME_HEIGHT]
    if getattr(config, "FAST_CAMERA_OPEN", False):
        # Speed Part 3: the picture size is given WHEN opening (the camera starts once, not twice)
        camera = cv2.VideoCapture(source, backend, size)
        if camera.isOpened():
            return camera
        camera.release()                                # this camera / driver refuses it -> as before
    camera = cv2.VideoCapture(source, backend)
    camera.set(cv2.CAP_PROP_FRAME_WIDTH, config.FRAME_WIDTH)
    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, config.FRAME_HEIGHT)
    return camera


def lock_camera(camera):
    """Camera upgrade 3: keeps the camera's CURRENT exposure, white balance and focus fixed for the lesson, so the
    picture (and the faces) do not get brighter / darker / bluer when a student moves or a cloud passes.
    Returns {setting: True if the camera accepted it}. Not every webcam allows this - then nothing changes."""
    accepted = {}
    exposure = camera.get(cv2.CAP_PROP_EXPOSURE)
    accepted["exposure"] = bool(camera.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0.25)) & bool(camera.set(cv2.CAP_PROP_EXPOSURE, exposure))
    white = camera.get(cv2.CAP_PROP_WB_TEMPERATURE)
    accepted["white_balance"] = bool(camera.set(cv2.CAP_PROP_AUTO_WB, 0)) & bool(white > 0 and camera.set(cv2.CAP_PROP_WB_TEMPERATURE, white))
    focus = camera.get(cv2.CAP_PROP_FOCUS)
    accepted["focus"] = bool(camera.set(cv2.CAP_PROP_AUTOFOCUS, 0)) & bool(camera.set(cv2.CAP_PROP_FOCUS, focus))
    return accepted


def unlock_camera(camera):
    """Back to automatic exposure, white balance and focus (end of the lesson)."""
    camera.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0.75)
    camera.set(cv2.CAP_PROP_AUTO_WB, 1)
    camera.set(cv2.CAP_PROP_AUTOFOCUS, 1)


def check_camera(source):
    """'Test camera' button: can we open this camera / video and read one picture?
    The picture is only checked in memory and thrown away. Returns (ok, message)."""
    name = f"Video {os.path.basename(source)}" if isinstance(source, str) else f"Camera {source}"
    with camera_free() as free:               # Step 2: never a second program part on the same camera
        if not free:
            return False, f"{name} is busy right now (a lesson or another camera check is using it)."
        camera = open_camera(source)
        try:
            ok, frame = camera.read() if camera.isOpened() else (False, None)
        finally:
            camera.release()
    if not ok or frame is None:
        return False, f"{name} not found or used by another app."
    height, width = frame.shape[:2]
    return True, f"{name} works ({width}x{height})."


def list_video_files():
    """Video files in the test_videos folder (offered on the Settings page)."""
    if not os.path.isdir(config.VIDEO_FOLDER):
        return []
    return sorted(os.path.join("test_videos", name) for name in os.listdir(config.VIDEO_FOLDER)
                  if name.lower().endswith((".mp4", ".avi", ".mov", ".mkv", ".wmv")))


def smooth(old, new, weight=0.1):
    """Moving average so FPS/latency numbers don't jump around."""
    return new if old == 0 else (1 - weight) * old + weight * new


def draw_student(frame, state, show_labels, neutral=False):
    """Box in the engagement colour + small label like 'S03 Sad'.
    neutral (observer study): a white box with the ID only - nothing about the system's answer."""
    x, y, w, h = state["box"]
    color = NEUTRAL_COLOR if neutral else LEVEL_COLORS[state["level"]]
    cv2.rectangle(frame, (x, y), (x + w, y + h), color, 2)
    if show_labels or neutral:
        # "S03 Sad"; side face: "S03 Sad?" (uncertain); no emotion: "S03 Small" (face too small) or "S03 Side"
        no_emotion = "Small" if state.get("too_small") else "Side"
        uncertain = "?" if state.get("side_emotion") else ""
        label = state["id"] if neutral else (f"{state['id']} {state['emotion'].capitalize() + uncertain}"
                                             if state["emotion"] else f"{state['id']} {no_emotion}")
        if state.get("far") and not neutral:
            label += " (far)"                    # Part 3: far face - emotion read, counts half
        (text_w, text_h), _ = cv2.getTextSize(label, FONT, 0.5, 1)
        top = max(y, text_h + 8)
        cv2.rectangle(frame, (x, top - text_h - 8), (x + text_w + 8, top), color, -1)
        cv2.putText(frame, label, (x + 4, top - 5), FONT, 0.5, LABEL_TEXT_COLOR, 1, cv2.LINE_AA)


def encode_jpeg(frame):
    """Picture -> JPEG bytes in memory (for the MJPEG live view). Never written to a file."""
    height, width = frame.shape[:2]
    if width > STREAM_MAX_WIDTH:
        frame = cv2.resize(frame, (STREAM_MAX_WIDTH, int(height * STREAM_MAX_WIDTH / width)))
    ok, buffer = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return buffer.tobytes() if ok else None


def clock(timestamp, fmt="%H:%M:%S"):
    return datetime.fromtimestamp(timestamp).strftime(fmt) if timestamp else None


def timeline_record(now, stats, activity="lecture"):
    """One second of class numbers (no images, no IDs) + the activity at that moment."""
    record = {
        "time": now,
        "activity": activity,
        "clock": clock(now),
        "minute": clock(now, "%H:%M"),
        "total": stats["total"],
        "high": stats["high"],
        "medium": stats["medium"],
        "low": stats["low"],
        "engagement_pct": round(stats["engagement_pct"], 1),
        "low_share_pct": round(stats["low_share_pct"], 1),
        "most_common_emotion": stats["most_common_emotion"],
        "emotion_counts": dict(stats["emotion_counts"]),     # for the AI teaching assistant
    }
    if "head_counts" in stats:                               # head direction switched on (upgrade Step A)
        record["head_counts"] = dict(stats["head_counts"])
        record["not_readable"] = stats["not_readable"]
        record["too_small"] = stats["too_small"]
    if "far" in stats:                                       # Part 3: far faces (emotion read, half weight)
        record["far"] = stats["far"]
    if "low_quality" in stats:                               # Step H: faces too dark / blurry (no emotion)
        record["low_quality"] = stats["low_quality"]
    if "alert_low_pct" in stats:                             # Step H: confirmed low share (used by the alert)
        record["alert_low_pct"] = round(stats["alert_low_pct"], 1)
    return record


def minute_history(timeline, minutes=config.HISTORY_MINUTES):
    """Average High/Medium/Low counts per minute, for the last N minutes."""
    groups = {}
    for record in timeline:
        groups.setdefault(record["minute"], []).append(record)
    history = []
    for minute in list(groups)[-minutes:]:
        records = groups[minute]
        history.append({
            "minute": minute,
            **{level: round(sum(r[level] for r in records) / len(records))
               for level in ("high", "medium", "low")},
        })
    return history


def public_student(state):
    """What the dashboard shows about one student (anonymous ID only)."""
    student = {
        "id": state["id"],
        "name": state["name"],
        "emotion": state["emotion"],
        "confidence": round(state["confidence"]),
        "level": state["level"],
        "participating": state["participating"],
        "engaged_pct": round(state["engaged_pct"]),
    }
    if "head" in state:                       # head direction switched on (config.HEAD_POSE ...)
        student["head"] = state["head"]
        student["emotion_readable"] = state["emotion_readable"]
        student["too_small"] = state.get("too_small", False)
    if "far" in state:                        # Part 3: far face (20-35 px): emotion read, counts half
        student["far"] = state["far"]
    if state.get("side_emotion"):             # side face: emotion shown with "?" (uncertain), counts half
        student["uncertain"] = True
    return student


def alert_numbers(alert):
    """An alert as plain numbers (times in seconds since 1970) - what the database saves."""
    numbers = {
        "number": alert.number,
        "started_at": alert.started_at,
        "fired_at": alert.fired_at,
        "ended_at": alert.ended_at,
        "peak_low_pct": round(alert.peak_low_pct, 1),
        "peak_at": alert.peak_at,
        "not_participating": alert.peak_not_participating,
        "total": alert.peak_total,
        "main_emotion": alert.main_emotion,
    }
    if alert.explain:                     # explainable alerts (upgrade Step B): reason numbers + English text
        numbers["explain"] = alert.explain
        numbers["explain_text"] = explain.reason_text(alert.explain)
    return numbers


def alert_to_dict(alert, now):
    shown = {
        "number": alert.number,
        "started": clock(alert.started_at),
        "fired": clock(alert.fired_at),
        "ended": clock(alert.ended_at),
        "duration_s": round(alert.duration(now)),
        "peak_low_pct": round(alert.peak_low_pct, 1),
        "peak_at": clock(alert.peak_at),
        "not_participating": alert.peak_not_participating,
        "total": alert.peak_total,
        "main_emotion": alert.main_emotion,
        "status": alert.status,
    }
    if alert.explain:
        shown["explain"] = alert.explain
    return shown
