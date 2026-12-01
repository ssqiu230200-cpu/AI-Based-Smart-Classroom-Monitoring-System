# ============================================================
# SMART CLASSROOM - Anonymous student tracking
# Gives every face an anonymous ID (S01, S02, ...) by POSITION only:
# a face in the next frame that is close to where a student was
# gets the same ID. No face recognition, no names, nothing saved.
# IDs restart from S01 every session (reset()).
# Camera upgrade 4 (config.STRONG_TRACKING): a lost face keeps its ID for ~2 s, faces are matched by distance in
# face widths with a size check, and a face passing through the picture is not counted as a student.
# ============================================================

import math
import time
from collections import deque

import config


class Track:
    """One anonymous student during the current session."""

    def __init__(self, number, box, now=None):
        self.number = number
        self.id = f"S{number:02d}"              # short ID shown on the camera, e.g. S03
        self.name = f"Student {number:02d}"     # shown in the students list
        self.box = box                          # (x, y, w, h) of the latest face
        self.missing = 0                        # frames in a row without a matching face
        # Last N emotion predictions, used for smoothing (see engagement.py)
        self.history = deque(maxlen=config.SMOOTHING_WINDOW)
        # Session counters for "engaged X% of session"
        self.observations = 0
        self.participating_observations = 0
        # Head direction (core/head_pose.py, only when switched on): last N (yaw, pitch) angles
        self.head = deque(maxlen=config.SMOOTHING_WINDOW)
        self.side_now = False                   # this frame's face is turned too far for the CNN
        self.yaw_now = None                     # this frame's head turn in degrees (None = not measured)
        # Stronger tracking (camera upgrade 4): when first / last seen, where it started, counted as a student yet?
        self.first_seen = self.last_seen = now
        self.first_center = self.center
        self.confirmed = False
        self.passing = False                    # moving across the room before it was confirmed
        self.home = self.center                 # the student's seat (set when confirmed, follows slowly)

    @property
    def center(self):
        x, y, w, h = self.box
        return (x + w / 2, y + h / 2)

    @property
    def width(self):
        return max(1, self.box[2], self.box[3])


class CentroidTracker:
    def __init__(self, max_distance=config.TRACK_MATCH_DISTANCE,
                 max_missing=config.TRACK_MAX_MISSING_FRAMES):
        self.max_distance = max_distance
        self.max_missing = max_missing
        self.reset()

    def reset(self):
        """Start a new session: forget all students, next ID is S01 again."""
        self.tracks = []
        self.next_number = 1

    @staticmethod
    def counted(track):
        """Is this track shown and counted as a student? Always, unless stronger tracking waits for confirmation."""
        return not config.STRONG_TRACKING or track.confirmed

    def update(self, boxes, now=None):
        """Matches the faces of a new frame to the known students.
        boxes: list of (x, y, w, h, ...) - extra values like the score are ignored.
        now: the time of this frame (stronger tracking only; default = the clock).
        Returns one Track per box, in the same order as boxes."""
        if config.STRONG_TRACKING:
            return self._update_strong(boxes, time.monotonic() if now is None else now)
        boxes = [tuple(b[:4]) for b in boxes]
        centers = [(x + w / 2, y + h / 2) for (x, y, w, h) in boxes]

        # 1. All (track, face) pairs that are close enough, nearest first
        pairs = []
        for t_index, track in enumerate(self.tracks):
            for b_index, center in enumerate(centers):
                distance = math.dist(track.center, center)
                if distance < self.max_distance:
                    pairs.append((distance, t_index, b_index))
        pairs.sort()

        # 2. Greedy matching: each student and each face is used only once
        matched = [None] * len(boxes)
        used_tracks = set()
        for _, t_index, b_index in pairs:
            if t_index in used_tracks or matched[b_index] is not None:
                continue
            track = self.tracks[t_index]
            track.box = boxes[b_index]
            track.missing = 0
            matched[b_index] = track
            used_tracks.add(t_index)

        # 3. Students not seen in this frame: count missing frames, forget them after a while
        for t_index, track in enumerate(self.tracks):
            if t_index not in used_tracks:
                track.missing += 1
        self.tracks = [t for t in self.tracks if t.missing <= self.max_missing]

        # 4. New faces get a new anonymous ID
        for b_index, box in enumerate(boxes):
            if matched[b_index] is None:
                track = Track(self.next_number, box)
                self.next_number += 1
                self.tracks.append(track)
                matched[b_index] = track

        return matched

    def _update_strong(self, boxes, now):
        """Camera upgrade 4: the same idea (nearest first, each face used once), but
        - distance counted in FACE WIDTHS (a far 20 px face and a near 150 px face are treated fairly)
        - a face much bigger or smaller than the student's face is never matched (someone walking past)
        - a lost student is kept TRACK_KEEP_SECONDS and may reappear a bit further away (head down and up)
        - a new face is counted only after TRACK_CONFIRM_SECONDS, unless it is passing through the picture."""
        boxes = [tuple(b[:4]) for b in boxes]
        centers = [(x + w / 2, y + h / 2) for (x, y, w, h) in boxes]
        pairs = []
        for t_index, track in enumerate(self.tracks):
            reach = config.TRACK_MATCH_FACE_WIDTHS * track.width * (1.5 if track.missing else 1.0)
            limit = max(reach, self.max_distance)          # small far faces: at least the old pixel limit
            # a lost student is looked for at his/her seat (home), not where the box was last
            reference = track.home if (track.confirmed and track.missing) else track.center
            for b_index, (box, center) in enumerate(zip(boxes, centers)):
                ratio = max(1, box[2], box[3]) / track.width
                if not 1 / config.TRACK_MAX_SIZE_RATIO <= ratio <= config.TRACK_MAX_SIZE_RATIO:
                    continue
                # a seated student never "walks away": a face far from the seat is someone else
                if track.confirmed and math.dist(track.home, center) / track.width > config.TRACK_PASSING_FACE_WIDTHS:
                    continue
                distance = math.dist(reference, center)
                if distance < limit:
                    pairs.append((distance / track.width, t_index, b_index))
        pairs.sort()

        matched = [None] * len(boxes)
        used_tracks = set()
        for _, t_index, b_index in pairs:
            if t_index in used_tracks or matched[b_index] is not None:
                continue
            track = self.tracks[t_index]
            track.box, track.missing, track.last_seen = boxes[b_index], 0, now
            if track.confirmed:                              # the seat moves only slowly (a student shifting)
                track.home = tuple(0.9 * h + 0.1 * c for h, c in zip(track.home, track.center))
            else:
                moved = math.dist(track.first_center, track.center) / track.width
                if moved > config.TRACK_PASSING_FACE_WIDTHS:
                    track.passing = True                      # crossing the room: someone walking past
                    track.first_seen, track.first_center = now, track.center    # wait again
                elif now - track.first_seen >= config.TRACK_CONFIRM_SECONDS:
                    track.confirmed, track.passing, track.home = True, False, track.center
            matched[b_index] = track
            used_tracks.add(t_index)

        for t_index, track in enumerate(self.tracks):
            if t_index not in used_tracks:
                track.missing += 1
        # a lost face is kept TRACK_KEEP_SECONDS; someone passing through the picture is forgotten at once
        self.tracks = [t for t in self.tracks if t.missing == 0
                       or (not t.passing and now - t.last_seen <= config.TRACK_KEEP_SECONDS)
                       or (t.passing and t.missing <= 2)]

        for b_index, box in enumerate(boxes):
            if matched[b_index] is None:
                track = Track(self.next_number, box, now)
                self.next_number += 1
                self.tracks.append(track)
                matched[b_index] = track
        return matched
