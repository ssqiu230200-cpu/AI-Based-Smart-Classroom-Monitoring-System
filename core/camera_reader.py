# ============================================================
# SMART CLASSROOM - Camera reader thread (speed plan Step 2)
#
# Before: the camera loop read a picture, then spent 100-500 ms on face detection / CNN, and only then read the
# next picture - the camera waited for the AI and the AI could work on a picture that was already old.
# Now: this small thread reads the camera ALL the time and keeps ONLY THE NEWEST picture (buffer of 1).
# Older pictures are simply overwritten (dropped) - the AI always gets the newest one, never an old one,
# and never the same one twice.
#
# Privacy: pictures stay in memory only; the old picture is overwritten by the next one. Nothing is saved.
# Switch: config.CAPTURE_THREAD (False = as before: the loop reads the camera itself).
# ============================================================

import threading
import time


class LatestFrameReader:
    """Wraps an opened cv2.VideoCapture. read() returns (ok, frame) with the NEWEST picture
    that was not given out before (waits for it, at most `timeout` seconds)."""

    def __init__(self, camera, timeout=2.0):
        self.camera = camera
        self.timeout = timeout
        self._new = threading.Condition()
        self._frame = None
        self._frame_time = 0.0              # time.monotonic() when the newest picture arrived
        self._number = 0                    # counts pictures from the camera
        self._given = 0                     # number of the last picture given to the AI
        self._failed = False
        self.dropped = 0                    # pictures overwritten before the AI took them (= never processed)
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="camera-reader", daemon=True)
        self._thread.start()

    # ---------------- the reader thread ----------------

    def _loop(self):
        while self._running:
            ok, frame = self.camera.read()
            with self._new:
                if not ok:
                    self._failed = True                 # the camera stopped sending pictures
                    self._new.notify_all()
                    return
                if self._number > self._given:
                    self.dropped += 1                   # the AI did not take the previous one: dropped
                self._frame, self._frame_time = frame, time.monotonic()
                self._number += 1
                self._new.notify_all()

    # ---------------- used by the camera loop (same as cv2.VideoCapture) ----------------

    def read(self):
        """The newest picture not given out yet. (False, None) if the camera stopped or nothing came in time."""
        with self._new:
            if not self._new.wait_for(lambda: self._number > self._given or self._failed or not self._running,
                                      timeout=self.timeout):
                return False, None
            if self._number == self._given:            # failed / closed and no new picture
                return False, None
            self._given = self._number
            self.given_time = self._frame_time
            frame, self._frame = self._frame, None      # hand it over (the reader keeps no copy)
            return True, frame

    given_time = 0.0                        # when the picture last given out arrived from the camera

    @property
    def frame_age(self):
        """Seconds since the picture last given out arrived from the camera (for the delay numbers)."""
        return time.monotonic() - self.given_time

    def isOpened(self):
        return self.camera.isOpened() and not self._failed

    def get(self, prop):
        return self.camera.get(prop)

    def set(self, prop, value):
        return self.camera.set(prop, value)

    def release(self):
        """Stops the reader thread, then closes the camera (the last picture is dropped)."""
        self._running = False
        with self._new:
            self._new.notify_all()
        self._thread.join(timeout=3)
        with self._new:
            self._frame = None
        self.camera.release()
