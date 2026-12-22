# ============================================================
# SMART CLASSROOM - Camera upgrade: SIMULATED classrooms for testing without a camera (memory only)
#
# FER2013 test faces (public data) are placed on a grey 1280 x 720 picture like students in rows:
#   graded_classroom()  front row big, back row small (for the small-face / tile test)
#   TrackingVideo       a short "video" made frame by frame: students sit still with a little movement, now and
#                       then a student looks down (face gone for 0.5-2.5 s, comes back a bit lower), and a person
#                       walks through the picture in front of the students (a big face crossing the room).
# The true position of every student is known, so faces found, ID switches and class counts can be measured.
# Nothing is ever written to disk - every frame exists only in memory.
# ============================================================

import glob
import os
import random

import cv2
import numpy as np

WIDTH, HEIGHT = 1280, 720
BACKGROUND = 110


def framed(face):
    """A FER2013 crop with a plain border, so YuNet sees a whole head (as in tools/camera/tiled_detection_test.py).
    Returns (picture, share of the picture that is the face)."""
    big = cv2.resize(face, (192, 192), interpolation=cv2.INTER_CUBIC)
    return cv2.copyMakeBorder(big, 64, 64, 64, 64, cv2.BORDER_CONSTANT, value=BACKGROUND), 192 / 320


def test_faces(count, seed=0):
    random.seed(seed)
    paths = random.sample(sorted(glob.glob(os.path.join("dataset", "FER2013", "test", "*", "*.jpg"))), count)
    return [cv2.imread(p, cv2.IMREAD_GRAYSCALE) for p in paths]


def paste(picture, face, x, y, size):
    """Puts a face `size` px wide with its top-left corner at (x, y). Returns the true face box."""
    block, share = framed(face)
    outer = max(2, round(size / share))
    block = cv2.resize(block, (outer, outer), interpolation=cv2.INTER_AREA)
    border = round(outer * (1 - share) / 2)
    top, left = y - border, x - border
    y0, x0 = max(0, top), max(0, left)
    y1, x1 = min(picture.shape[0], top + outer), min(picture.shape[1], left + outer)
    if y1 > y0 and x1 > x0:
        picture[y0:y1, x0:x1] = block[y0 - top:y1 - top, x0 - left:x1 - left]
    return (x, y, size, size)


ROW_SIZES = [60, 44, 34, 27, 22]          # front -> back (px): what a 1280 x 720 camera sees in a normal room


def graded_classroom(seed=0, row_sizes=ROW_SIZES, per_row=5):
    """25 students in 5 rows, the front row big, the back row small. Returns (BGR picture, true boxes, sizes)."""
    faces = test_faces(len(row_sizes) * per_row, seed)
    picture = np.full((HEIGHT, WIDTH), BACKGROUND, np.uint8)
    boxes, sizes = [], []
    for row, size in enumerate(row_sizes):
        y = HEIGHT - 40 - size - row * (HEIGHT - 80) // len(row_sizes)       # front row at the bottom
        for column in range(per_row):
            x = 100 + column * (WIDTH - 200) // per_row + (row % 2) * 40
            boxes.append(paste(picture, faces[row * per_row + column], x, y, size))
            sizes.append(size)
    return cv2.cvtColor(picture, cv2.COLOR_GRAY2BGR), boxes, sizes


class TrackingVideo:
    """A simulated lesson of `seconds` at `fps` frames per second (frames made one by one, in memory).
    frame(i) -> (BGR picture, {student number: true box or None when the face is hidden}, time in seconds)."""

    ROWS = [(110, 4), (85, 5), (65, 5), (50, 6)]           # (face size px, students) front -> back = 20 students

    def __init__(self, seconds=60, fps=6.5, seed=0, head_down_per_minute=2, walkers=3):
        self.fps, self.count = fps, int(seconds * fps)
        rng = np.random.default_rng(seed)
        self.rng_seed = seed
        self.students = []
        faces = test_faces(sum(n for _, n in self.ROWS) + walkers, seed)
        for row, (size, n) in enumerate(self.ROWS):
            y = HEIGHT - 50 - size - row * 150
            for column in range(n):
                x = 80 + column * (WIDTH - 160 - size) // max(1, n - 1)
                self.students.append({"face": faces[len(self.students)], "x": x, "y": y, "size": size,
                                      "down": self._downs(rng, seconds, head_down_per_minute)})
        # people walking through the picture in front of the students (a big face, 3-4 s from side to side)
        self.walkers = []
        for k in range(walkers):
            start = (k + 1) * seconds / (walkers + 1)
            self.walkers.append({"face": faces[-(k + 1)], "start": start, "duration": rng.uniform(3, 4),
                                 "y": int(rng.integers(260, 380)), "size": 200, "left_to_right": k % 2 == 0})

    @staticmethod
    def _downs(rng, seconds, per_minute):
        """When this student looks down: [(start, end)] in seconds."""
        downs = []
        for _ in range(rng.poisson(per_minute * seconds / 60)):
            start = rng.uniform(2, seconds - 3)
            downs.append((start, start + rng.uniform(0.5, 2.5)))
        return downs

    def frame(self, index):
        t = index / self.fps
        picture = np.full((HEIGHT, WIDTH), BACKGROUND, np.uint8)
        rng = np.random.default_rng(self.rng_seed * 100000 + index)
        truth = {}
        for number, s in enumerate(self.students):
            down = next(((a, b) for a, b in s["down"] if a <= t < b), None)
            if down:
                truth[number] = None                                      # looking down: no face to see
                continue
            # just after looking up, the face is still a bit lower (head coming up)
            after = min((t - b for a, b in s["down"] if t >= b), default=99)
            lower = int(0.5 * s["size"] * max(0, 1 - after / 0.6)) if after < 0.6 else 0
            jx, jy = (int(v) for v in rng.integers(-2, 3, 2))
            truth[number] = paste(picture, s["face"], s["x"] + jx, s["y"] + jy + lower, s["size"])
        walker_box = None
        for w in self.walkers:
            share = (t - w["start"]) / w["duration"]
            if 0 <= share <= 1:
                travel = -w["size"] + share * (WIDTH + w["size"])
                x = int(travel if w["left_to_right"] else WIDTH - w["size"] - travel)
                walker_box = paste(picture, w["face"], x, w["y"], w["size"])
        # a student behind the walker (the walker's whole head and shoulders area) is hidden
        if walker_box:
            wx, wy, ws, _ = walker_box
            border = round(ws / 0.6 * 0.2)
            left, top, right, bottom = wx - border, wy - border, wx + ws + border, wy + ws + border
            for number, box in truth.items():
                if box and left < box[0] + box[2] / 2 < right and top < box[1] + box[3] / 2 < bottom:
                    truth[number] = None
        return cv2.cvtColor(picture, cv2.COLOR_GRAY2BGR), truth, t
