# ============================================================
# SMART CLASSROOM - per-second observation schedule (Phase 1 timer fix, Dec 2026)
#
# Before: a record was made when "1 second had passed since the last record", at the first processed frame after
# that. Every record came a little late (0-150 ms, one frame), the next second was counted from THAT late moment,
# so the lateness added up and ~5-15 % of the seconds of a lesson got no record (timer drift).
#
# Now: the lesson is cut into fixed intervals from its start, on the monotonic clock (not changed by a clock
# adjustment):   interval k = [start + k * 1 s, start + (k + 1) * 1 s)
#   - each interval has a stable number k (saved with the record: records.interval_index, unique per lesson)
#   - the record of interval k is the first processed camera frame that was TAKEN inside interval k
#     (its own observation time is kept) - a frame can never fill another interval, so nothing is duplicated
#   - an interval without a frame stays EMPTY: it is reported as a gap with a reason, never filled with an old
#     prediction and never counted as 0 % engagement
# The schedule never drifts: interval k always starts exactly k seconds after the lesson start.
# ============================================================

import math
import threading

import config

# Why an interval has no observation (the "missing" reasons of the quality labels)
GAP_REASONS = ("camera_disconnected", "stale", "processing_delayed", "write_failed", "missing")
# Quality of one saved second (records.quality)
RECORD_QUALITIES = ("valid", "no_faces", "insufficient", "low_confidence")


def record_quality(stats, students):
    """The quality label of one observed second, from what the camera loop already knows (no new threshold):
      no_faces        no face counted in this second (no usable faces)
      insufficient    faces counted, but none with a readable emotion (e.g. all too small, turned or dark):
                      the engagement then comes from the head direction only
      low_confidence  the students' readable emotions were, on average, below the AI Model Supervisor's
                      low-confidence limit (config.SUPERVISOR_LOW_CONFIDENCE, top emotion under 50 %)
      valid           everything else"""
    if not stats["total"]:
        return "no_faces"
    readable = [s for s in students if s.get("emotion")]
    if not readable:
        return "insufficient"
    mean_confidence = sum(s.get("confidence", 0.0) for s in readable) / len(readable)       # 0-100
    if mean_confidence < 100 * config.SUPERVISOR_LOW_CONFIDENCE:
        return "low_confidence"
    return "valid"


class IntervalClock:
    """The fixed schedule of one lesson. All times are time.monotonic() seconds. Thread-safe."""

    def __init__(self, interval=None):
        self.interval = float(interval or config.UPDATE_INTERVAL_SECONDS)
        self.lock = threading.Lock()
        self.start_mono = None
        self.start_wall = None
        self.last = -1                     # the newest interval that has a record
        self.last_observed = None          # observation time of the newest frame seen
        self.last_publish = None           # when the newest result was published (processing time check)
        self.flags = set()                 # what happened since the newest record (for the gap reason)
        self.recorded = 0
        self.offsets = []                  # observation time inside its interval (drift check), seconds

    def start(self, start_mono, start_wall):
        with self.lock:
            self.start_mono, self.start_wall = start_mono, start_wall
            self.last, self.last_observed, self.last_publish = -1, None, None
            self.flags, self.recorded, self.offsets = set(), 0, []

    @property
    def running(self):
        return self.start_mono is not None

    def index(self, mono):
        return int(math.floor((mono - self.start_mono) / self.interval))

    def wall(self, mono):
        """The wall-clock time (time.time()) of a monotonic moment of this lesson."""
        return self.start_wall + (mono - self.start_mono)

    def note(self, flag):
        """camera_disconnected / stale / processing_delayed / write_failed - remembered for the next gap."""
        with self.lock:
            self.flags.add(flag)

    def observe(self, observed, published):
        """A processed frame, taken at `observed`, published at `published`.
        Returns (interval number or None, [gaps]) - None = this frame does not start a new interval (a second
        frame inside the same interval, or an old frame): it updates the live view only, it is never saved twice.
        Each gap = {"first": k, "last": k, "reason": ...} for intervals that got no frame at all."""
        with self.lock:
            if self.start_mono is None or observed < self.start_mono:
                return None, []
            if self.last_publish is not None and published - self.last_publish > self.interval:
                self.flags.add("processing_delayed")        # one frame took longer than a whole interval
            self.last_publish = published
            if self.last_observed is not None and observed <= self.last_observed:
                self.flags.add("stale")                      # the camera gave the same / an older picture again
                return None, []
            self.last_observed = observed
            k = self.index(observed)
            if k <= self.last:
                return None, []
            gaps = self._gaps(self.last + 1, k - 1)
            self.last = k
            self.recorded += 1
            self.offsets.append(observed - (self.start_mono + k * self.interval))
            self.flags = set()
            return k, gaps

    def finish(self, end_mono):
        """At Stop: the complete intervals after the newest record that got no frame. Returns (expected, [gaps]).
        expected = the number of COMPLETE intervals of the lesson (the last, unfinished second is not expected)."""
        with self.lock:
            if self.start_mono is None:
                return 0, []
            expected = max(0, int(math.floor((end_mono - self.start_mono) / self.interval)))
            gaps = self._gaps(self.last + 1, expected - 1)
            self.start_mono = None
            return expected, gaps

    def _gaps(self, first, last):
        if last < first:
            return []
        for reason in ("camera_disconnected", "processing_delayed", "stale"):     # the most specific known cause
            if reason in self.flags:
                return [{"first": first, "last": last, "reason": reason}]
        return [{"first": first, "last": last, "reason": "missing"}]

    def drift(self):
        """Timer drift numbers of this lesson so far: where inside its interval each record was observed.
        With the fixed schedule this stays between 0 and 1 interval for the whole lesson (no adding up)."""
        with self.lock:
            offsets = list(self.offsets)
        if not offsets:
            return {"records": 0}
        offsets.sort()
        return {"records": len(offsets), "mean_ms": round(1000 * sum(offsets) / len(offsets), 1),
                "p95_ms": round(1000 * offsets[int(0.95 * (len(offsets) - 1))], 1),
                "max_ms": round(1000 * offsets[-1], 1)}
