# ============================================================
# SMART CLASSROOM - Demo mode (simulated classroom)
# For presentations: 24 simulated students (anonymous silhouettes), no camera and no AI model.
# It uses the SAME smoothing, class statistics and alert logic as the
# real system - only the emotions come from a simulation instead of the CNN.
#
# Lesson pattern (repeats every 5 minutes):
#   0:00-1:00 attentive, 1:00-3:20 a "boring" part (more sad/bored faces, long
#   enough that an alert appears after the 60 s trigger time), 3:20-5:00 attentive again.
# Demo lessons are saved only in the demo database (config.DEMO_DATABASE_PATH).
# ============================================================

import math
import random
import time

import cv2
import numpy as np

import config
from core.engagement import EMOTIONS, ENGAGEMENT_MAP, student_state, update_student
from core.engine import BaseEngine, draw_student, encode_jpeg, smooth
from core.tracker import Track

WIDTH, HEIGHT = 1280, 720
COLUMNS, ROWS = 6, 4
FRAMES_PER_SECOND = 10
PREDICTIONS_PER_SECOND = 2

CYCLE_SECONDS = 300
DIP_START, DIP_END = 60, 200

# Which emotions a simulated student shows, built from models/labels.json.
# Typical classroom weights; an emotion not listed here gets weight 1.
TYPICAL_WEIGHT = {"neutral": 5, "happy": 4, "surprise": 1, "sad": 5, "fear": 2, "angry": 1.5, "disgust": 1.5}


def emotion_choices(levels):
    emotions = [e for e in EMOTIONS if ENGAGEMENT_MAP[e] in levels]
    return emotions, [TYPICAL_WEIGHT.get(e, 1) for e in emotions]


ENGAGED_EMOTIONS = emotion_choices(("High", "Medium"))
LOW_EMOTIONS = emotion_choices(("Low",))


class SimulatedStudent:
    def __init__(self, number, seat, rng):
        self.track = Track(number, (0, 0, 0, 0))
        self.seat = seat                                # (x, y, face size) in the picture
        self.attentiveness = rng.uniform(0.75, 0.98)    # chance to look engaged in a normal phase
        self.emotion = "neutral"
        self.away_until = 0                             # looking away / face hidden until this time
        self.phase = rng.uniform(0, 2 * math.pi)        # for small head movements


class DemoEngine(BaseEngine):
    is_demo = True
    camera_name = "Demo classroom (simulated)"

    def __init__(self, students=config.DEMO_STUDENTS, seed=None):
        super().__init__()
        self.number_of_students = students
        self.rng = random.Random(seed)

    def _run(self):
        students = self._create_students()
        start = time.time()
        next_prediction = 0
        fps = 0.0
        latency_ms = 0.0
        previous = time.perf_counter()

        while self.running:
            loop_start = time.perf_counter()
            now = time.time()
            lesson_time = now - start

            if now >= next_prediction:
                next_prediction = now + 1 / PREDICTIONS_PER_SECOND
                for student in students:
                    self._simulate_emotion(student, lesson_time, now)

            visible = [s for s in students if s.away_until <= now and s.track.history]
            states = [student_state(s.track) for s in visible]
            for student, state in zip(visible, states):
                state["box"] = student.track.box = self._face_box(student, lesson_time)

            frame = self._draw_classroom(visible, states, lesson_time)
            latency_ms = smooth(latency_ms, (time.perf_counter() - loop_start) * 1000)
            jpeg = encode_jpeg(frame)

            current = time.perf_counter()
            fps = smooth(fps, 1 / max(current - previous, 1e-6))
            previous = current
            self._publish(states, jpeg, fps, latency_ms, f"{WIDTH}x{HEIGHT}")
            time.sleep(max(0, 1 / FRAMES_PER_SECOND - (time.perf_counter() - loop_start)))

    # ---------------- simulation ----------------

    def _create_students(self):
        students = []
        for number in range(1, self.number_of_students + 1):
            row, column = divmod(number - 1, COLUMNS)
            row = row % ROWS
            # Back rows are higher up and smaller (simple perspective)
            size = 70 + row * 14
            y = 150 + row * 145
            spacing = (WIDTH - 160) / (COLUMNS - 1)
            x = 80 + column * spacing
            students.append(SimulatedStudent(number, (x, y, size), self.rng))
        return students

    def _simulate_emotion(self, student, lesson_time, now):
        if student.away_until > now:
            return
        if self.rng.random() < 0.003:                       # sometimes looks away for 2-6 s
            student.away_until = now + self.rng.uniform(2, 6)
            return

        in_dip = DIP_START <= lesson_time % CYCLE_SECONDS < DIP_END
        # Strong enough that the low share stays above 25% for the whole dip, so the alert shows reliably
        engaged_chance = student.attentiveness - (0.4 if in_dip else 0)

        # Emotions change slowly: most of the time the student keeps the current one
        if self.rng.random() > 0.85 or not student.track.history:
            choices = ENGAGED_EMOTIONS if self.rng.random() < engaged_chance else LOW_EMOTIONS
            student.emotion = self.rng.choices(*choices)[0]

        update_student(student.track, self._fake_prediction(student.emotion))

    def _fake_prediction(self, emotion):
        """Looks like a CNN output: most probability on one emotion, a bit on the others."""
        confidence = self.rng.uniform(0.55, 0.9)
        noise = np.array([self.rng.random() for _ in EMOTIONS])
        probabilities = noise / noise.sum() * (1 - confidence)     # spread the rest randomly
        probabilities[EMOTIONS.index(emotion)] += confidence
        return probabilities

    def _face_box(self, student, lesson_time):
        x, y, size = student.seat
        dx = 6 * math.sin(lesson_time * 0.7 + student.phase)     # small head movement
        dy = 3 * math.sin(lesson_time * 0.5 + student.phase)
        return (int(x + dx - size / 2), int(y + dy - size / 2), int(size), int(size))

    # ---------------- drawing (anonymous silhouettes, not real people) ----------------

    def _draw_classroom(self, visible, states, lesson_time):
        frame = self._background()
        for row in range(ROWS):                                   # desk rows as thin lines
            y = 150 + row * 145 + 52 + row * 6
            cv2.line(frame, (40, y), (WIDTH - 40, y), (92, 62, 40), 2, cv2.LINE_AA)
        for student, state in zip(visible, states):
            self._draw_silhouette(frame, state["box"])
            draw_student(frame, state, self.show_labels)
        cv2.putText(frame, "SIMULATED CLASSROOM  |  DEMO DATA", (24, 44), cv2.FONT_HERSHEY_SIMPLEX,
                    0.6, (230, 200, 160), 1, cv2.LINE_AA)
        return frame

    @staticmethod
    def _background():
        """Dark navy picture, a little lighter at the top (made once, then copied)."""
        if not hasattr(DemoEngine, "_cached_background"):
            column = np.linspace(1.0, 0.45, HEIGHT)[:, None, None]
            DemoEngine._cached_background = (np.array([70, 34, 14]) * column).astype(np.uint8) \
                .repeat(WIDTH, axis=1)
        return DemoEngine._cached_background.copy()

    @staticmethod
    def _draw_silhouette(frame, box):
        """Head and shoulders in a neutral blue-grey - no face, no identity."""
        x, y, w, h = box
        cx, cy = x + w // 2, y + int(h * 0.42)
        color = (150, 120, 96)
        cv2.ellipse(frame, (cx, y + h + int(h * 0.28)), (int(w * 0.58), int(h * 0.45)), 0, 180, 360, color, -1,
                    cv2.LINE_AA)
        cv2.ellipse(frame, (cx, cy), (int(w * 0.30), int(h * 0.36)), 0, 0, 360, (172, 140, 114), -1, cv2.LINE_AA)
