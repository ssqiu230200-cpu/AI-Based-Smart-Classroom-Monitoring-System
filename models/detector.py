# ============================================================
# SMART CLASSROOM - Face detection
# Finds faces in a camera frame. Two methods (choose in config.py):
#   "yunet" - modern ONNX face detector (default, finds more faces)
#   "haar"  - classic OpenCV Haar Cascade (used in webcam_emotion.py)
# The frame is only read here; nothing is saved.
# ============================================================

import threading
import time

import cv2

import config

TILE_REMEMBER_BELOW_PX = 64          # only SMALL tile faces are remembered (bigger ones are found on every frame)


def overlap(a, b):
    """Intersection over union of two (x, y, w, h, ...) boxes: 0 = apart, 1 = the same box."""
    ax, ay, aw, ah = a[:4]
    bx, by, bw, bh = b[:4]
    inter_w, inter_h = max(0, min(ax + aw, bx + bw) - max(ax, bx)), max(0, min(ay + ah, by + bh) - max(ay, by))
    inter = inter_w * inter_h
    union = aw * ah + bw * bh - inter
    return inter / union if union else 0.0


def merge(found, same=0.4):
    """A face found in the whole picture AND in a part (or in two overlapping parts) is kept once:
    the box with the higher YuNet score wins (non-maximum suppression)."""
    kept = []
    for face, points in sorted(found, key=lambda item: -item[0][4]):
        if all(overlap(face, other) < same for other, _ in kept):
            kept.append((face, points))
    return kept


def make_yunet():
    """YuNet, ready to use. config.YUNET_BACKEND "onnxruntime" (v1.4.0): the same model file and the same results, 2-3 x
    faster (models/yunet_fast.py). "opencv", or a missing package: OpenCV runs it, as before."""
    if getattr(config, "YUNET_BACKEND", "opencv") == "onnxruntime":
        try:
            from models.yunet_fast import FastYuNet
            return FastYuNet()
        except Exception as problem:                 # package missing / model not readable this way: never stop
            print(f"YuNet with ONNX Runtime is not available ({type(problem).__name__}: {problem}) - using OpenCV.")
    # Input size is set again for every frame in detect(), so (320, 320) is just a start value
    return cv2.FaceDetectorYN_create(config.YUNET_PATH, "", (320, 320), score_threshold=config.YUNET_SCORE_THRESHOLD)


class FaceDetector:
    def __init__(self, method=config.FACE_DETECTOR):
        self.method = method
        self.last_landmarks = []
        self.last_too_small = 0                  # faces found but smaller than MIN_FACE_SIZE_COUNT (setup assistant)
        # Camera upgrade 1: the faces of the last tile pass (memory only) and when it ran
        self._tile_faces, self._tile_time, self._tile_busy = [], -1e9, False
        self._tile_lock, self._tile_model = threading.Lock(), None
        if method == "yunet":
            self.model = make_yunet()
        elif method == "haar":
            # Uses the copy in the project folder (OpenCV 5 no longer ships it in cv2.data)
            self.model = cv2.CascadeClassifier(config.HAAR_PATH)
            if self.model.empty():
                raise RuntimeError(f"Could not load Haar Cascade from {config.HAAR_PATH}")
        else:
            raise ValueError(f"Unknown face detector '{method}'. Use 'yunet' or 'haar'.")

    def detect(self, frame):
        """Returns a list of faces as (x, y, w, h, score) boxes inside the frame.
        self.last_landmarks then holds, in the same order, the 5 face points of each face
        (right eye, left eye, nose, right and left mouth corner) - YuNet only, None for Haar.
        They are used only to see if a face looks to the front (critical emotion capture)."""
        if self.method == "yunet":
            found = self._detect_yunet(frame)
            if config.TILED_DETECTION:                    # small faces: also look at enlarged parts of the picture
                if getattr(config, "TILE_EVERY_N_SECONDS", 0) > 0:
                    found = found + self._remembered_tile_faces(frame, found)   # tiles only every N seconds
                else:
                    found = merge(found + self._detect_tiles(frame))           # tiles on every frame (as before)
        else:
            found = [(face, None) for face in self._detect_haar(frame)]
        self.last_too_small = sum(1 for face, _ in found if not self._big_enough(face))
        kept = [(self._clip(face, frame), points) for face, points in found if self._big_enough(face)]
        self.last_landmarks = [points for _, points in kept]
        return [face for face, _ in kept]

    def _remembered_tile_faces(self, frame, found):
        """Camera upgrade 1: a tile pass every TILE_EVERY_N_SECONDS (in a second thread when TILE_IN_BACKGROUND).
        Between passes the SMALL faces of the last pass are used again - students sit still - except where this
        frame's normal detection already found a face (so a face is never counted twice)."""
        now = time.monotonic()
        if now - self._tile_time >= config.TILE_EVERY_N_SECONDS and not self._tile_busy:
            self._tile_time = now
            if config.TILE_IN_BACKGROUND:
                self._tile_busy = True
                threading.Thread(target=self._tile_worker, args=(frame.copy(),), daemon=True).start()
            else:
                self._store_tiles(self._detect_tiles(frame))
        with self._tile_lock:
            remembered = list(self._tile_faces)
        return [(face, points) for face, points in remembered
                if all(overlap(face, other) < 0.1 for other, _ in found)]

    def _tile_worker(self, frame):
        """The tile pass in the background, with its OWN YuNet (one detector must not be used by two threads).
        The frame is a copy in memory and is thrown away afterwards."""
        try:
            if self._tile_model is None:
                self._tile_model = make_yunet()
            self._store_tiles(self._detect_tiles(frame, self._tile_model))
        finally:
            self._tile_busy = False

    def _store_tiles(self, faces):
        small = [(face, points) for face, points in merge(faces) if min(face[2], face[3]) < TILE_REMEMBER_BELOW_PX]
        with self._tile_lock:
            self._tile_faces = small

    def _detect_yunet(self, frame, model=None):
        model = model or self.model
        height, width = frame.shape[:2]
        model.setInputSize((width, height))
        _, detections = model.detect(frame)
        if detections is None:
            return []
        # Each detection: x, y, w, h, 10 landmark values (5 points), score (index 14)
        return [((int(d[0]), int(d[1]), int(d[2]), int(d[3]), float(d[14])),
                 [(float(d[i]), float(d[i + 1])) for i in range(4, 14, 2)]) for d in detections]

    def _detect_tiles(self, frame, model=None):
        """YuNet on 2 x 2 overlapping parts of the FULL picture, each enlarged x TILE_UPSCALE. The boxes and face
        points are moved back to full-picture coordinates. The parts exist only in memory."""
        height, width = frame.shape[:2]
        tile_w, tile_h = int(width / 2 * (1 + config.TILE_OVERLAP)), int(height / 2 * (1 + config.TILE_OVERLAP))
        scale, found = config.TILE_UPSCALE, []
        # TILE_TOP_ONLY: only the top half (the back rows, where faces are small) - half the time
        for top in ((0,) if getattr(config, "TILE_TOP_ONLY", False) else (0, height - tile_h)):
            for left in (0, width - tile_w):
                part = cv2.resize(frame[top:top + tile_h, left:left + tile_w], None, fx=scale, fy=scale,
                                  interpolation=cv2.INTER_LINEAR)
                for (x, y, w, h, score), points in (self._detect_yunet(part) if model is None
                                                    else self._detect_yunet(part, model)):
                    box = (int(x / scale) + left, int(y / scale) + top, int(w / scale), int(h / scale), score)
                    found.append((box, [(px / scale + left, py / scale + top) for px, py in points]))
        return found

    def _detect_haar(self, frame):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        boxes = self.model.detectMultiScale(gray, scaleFactor=1.3, minNeighbors=5)
        # Haar gives no confidence score, so every face gets 1.0
        return [(int(x), int(y), int(w), int(h), 1.0) for (x, y, w, h) in boxes]

    @staticmethod
    def _big_enough(face):
        _, _, w, h, _ = face
        return w >= config.MIN_FACE_SIZE_COUNT and h >= config.MIN_FACE_SIZE_COUNT

    @staticmethod
    def _clip(face, frame):
        """Keeps the box inside the frame (YuNet can return boxes partly outside it)."""
        x, y, w, h, score = face
        frame_h, frame_w = frame.shape[:2]
        x, y = max(0, x), max(0, y)
        w, h = min(w, frame_w - x), min(h, frame_h - y)
        return (x, y, w, h, score)
