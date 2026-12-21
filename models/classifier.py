# ============================================================
# SMART CLASSROOM - Emotion classification
# Loads the trained CNN and predicts the emotion of each face.
# Face crops exist only in memory for the prediction; nothing is saved.
# ============================================================

import json
import math
import os

import cv2
import numpy as np
import tensorflow as tf
from tensorflow.keras.models import load_model

import config


def compiled(model):
    """tf.function turns the model into a compiled graph once: ~8 ms instead of ~50 ms per call.
    The shape allows any number of faces (None) of 48x48x1. Warm-up: the first call builds the graph."""
    run = tf.function(lambda batch: model(batch, training=False),
                      input_signature=[tf.TensorSpec([None, config.IMAGE_SIZE, config.IMAGE_SIZE, 1], tf.float32)])
    run(np.zeros((1, config.IMAGE_SIZE, config.IMAGE_SIZE, 1), "float32"))
    return run


class OnnxModel:
    """Final upgrade Part 5: my CNN as an ONNX file, run by ONNX Runtime on the CPU. Called like the compiled
    Keras model: model(batch).numpy() -> one row of 7 probabilities per face."""

    def __init__(self, path):
        import onnxruntime                                     # only needed when INFERENCE_BACKEND = "onnx"
        self.session = onnxruntime.InferenceSession(path, providers=["CPUExecutionProvider"])
        self.input = self.session.get_inputs()[0].name

    def __call__(self, batch):
        result = self.session.run(None, {self.input: np.ascontiguousarray(batch, dtype=np.float32)})[0]
        return _Answer(result)


class _Answer:
    def __init__(self, values):
        self.values = values

    def numpy(self):
        return self.values


def runner(model_path):
    """The fastest way to run this model: its ONNX file when INFERENCE_BACKEND = "onnx" and the file exists,
    else the compiled Keras model (as before)."""
    if getattr(config, "INFERENCE_BACKEND", "keras") == "onnx":
        name = next((k for k, f in config.MODEL_FILES.items() if f == os.path.basename(model_path)), None)
        onnx_path = os.path.join(config.MODELS_DIR, config.ONNX_FILES[name]) if name else None
        if onnx_path and os.path.exists(onnx_path):
            return OnnxModel(onnx_path)
        print(f"INFERENCE_BACKEND onnx: no ONNX file for {os.path.basename(model_path)} - using Keras.")
    return compiled(load_model(model_path, compile=False))


def temper(probabilities, temperature):
    """Temperature scaling (final upgrade Step H, item 10): makes a model's confidence honest.
    p ** (1/T), then made to add up to 1 again - the same as dividing the logits by T. T > 1 = less sure,
    T < 1 = surer. The order of the emotions never changes, so one model's top emotion stays the same."""
    if temperature == 1.0:
        return probabilities
    scaled = np.power(np.clip(probabilities, 1e-12, 1.0), 1.0 / temperature)
    return scaled / scaled.sum(axis=1, keepdims=True)


def temperature(model_key):
    """The temperature of one model (1.0 = not scaled, or TEMPERATURE_SCALING off)."""
    if not getattr(config, "TEMPERATURE_SCALING", False):
        return 1.0
    return config.TEMPERATURES.get(model_key, 1.0)


def v3_weight(yaw):
    """Upgrade Step G (ensemble_pose): how much v3 counts for a face turned by `yaw` degrees (v4 gets the rest).
    No head direction (Haar, or not measured) = treated as a frontal face."""
    tuned = getattr(config, "ENSEMBLE_TUNED_WEIGHTS", False)          # model upgrade Step 1 (off = as before)
    if yaw is None or abs(yaw) < config.ENSEMBLE_FRONTAL_YAW:
        return config.TUNED_FRONTAL_WEIGHT_V3 if tuned else config.ENSEMBLE_FRONTAL_WEIGHT_V3
    return config.TUNED_SIDE_WEIGHT_V3 if tuned else config.ENSEMBLE_SIDE_WEIGHT_V3


def class_bias(probabilities, labels):
    """Model upgrade Step 1 (config.CLASS_BIAS_CALIBRATION): probability x e^bias per emotion, then made to add
    up to 1 again - so rare emotions are not always pushed down to neutral / sad. Off = unchanged."""
    if not getattr(config, "CLASS_BIAS_CALIBRATION", False) or len(probabilities) == 0:
        return probabilities
    scaled = probabilities * np.exp(np.array([config.CLASS_BIAS.get(e, 0.0) for e in labels]))[None, :]
    return scaled / scaled.sum(axis=1, keepdims=True)


class EmotionClassifier:
    def __init__(self, model_path=config.MODEL_PATH, mode=None):
        # compile=False: we only predict, so the training settings are not needed
        # Part 5: run by ONNX Runtime when INFERENCE_BACKEND = "onnx" (same network, same weights), else Keras
        self._run_model = runner(model_path)
        # Upgrade Step G: v4 works TOGETHER with v3 (v3 is never replaced). Without the v4 file: v3 alone.
        self.mode = mode or config.MODEL_MODE
        self._run_v4 = self._run_far = None
        if self.mode == "ensemble_pose":
            # partner of v3: V4_MODEL (v4b); if that file is missing, v4; if that is missing too, v3 alone
            partner = next((p for p in (config.V4_MODEL_PATH, getattr(config, "V4_FALLBACK_PATH", None))
                            if p and os.path.exists(p)), None)
            self.partner = os.path.basename(partner) if partner else None
            # "v4b" / "v4": the name of the partner model, for its temperature
            self.partner_key = next((k for k, f in config.MODEL_FILES.items() if f == self.partner), None)
            if partner:
                if os.path.abspath(partner) != os.path.abspath(config.V4_MODEL_PATH):
                    print(f"{os.path.basename(config.V4_MODEL_PATH)} not found - using {self.partner} with v3.")
                self._run_v4 = runner(partner)
            else:
                print(f"MODEL_MODE ensemble_pose: {os.path.basename(config.V4_MODEL_PATH)} not found - using v3 only.")
                self.mode = "v3"
            # Far faces (Part 2): v3 + v4b, only when chosen and the v4b file exists (else as near faces)
            if self._run_v4 is not None and config.FAR_FACE_MODEL == "v4b" and os.path.exists(config.V4B_MODEL_PATH):
                same = os.path.abspath(config.V4B_MODEL_PATH) == os.path.abspath(config.V4_MODEL_PATH)
                self._run_far = self._run_v4 if same else runner(config.V4B_MODEL_PATH)
        # RAF-DB test: v5 as a third model, only when V5_MIX_WEIGHT > 0 and the file exists (else as before)
        self._run_v5 = None
        if self._run_v4 is not None and getattr(config, "V5_MIX_WEIGHT", 0.0) > 0 and os.path.exists(config.V5_MODEL_PATH):
            self._run_v5 = runner(config.V5_MODEL_PATH)
        with open(config.LABELS_PATH) as f:
            self.labels = json.load(f)["labels"]

    def preprocess(self, gray, box, points=None):
        """Cuts one face out of the grayscale frame and prepares it exactly like in training:
        48x48 pixels, values scaled from 0-255 to 0-1.
        points (YuNet's 5 face points, optional): the face is first turned so the eyes are level."""
        x, y, w, h = box[:4]
        face = align_face(gray, box, points) if points else gray[y:y+h, x:x+w]
        face = light_fix(cv2.resize(face, (config.IMAGE_SIZE, config.IMAGE_SIZE)))
        return face.astype("float32") / 255.0

    def predict(self, frame, boxes, landmarks=None, yaws=None):
        """Predicts all faces in one go (much faster than one by one).
        landmarks: the 5 face points per box (only given when config.FACE_ALIGNMENT is on).
        yaws: each face's head turn in degrees (ensemble_pose only; None = frontal).
        Returns an array with one row of 7 probabilities per face, in label order."""
        self.last_parts = None
        if len(boxes) == 0:
            return np.empty((0, len(self.labels)))
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        landmarks = landmarks or [None] * len(boxes)
        batch = np.array([self.preprocess(gray, box, points) for box, points in zip(boxes, landmarks)])
        batch = batch.reshape(-1, config.IMAGE_SIZE, config.IMAGE_SIZE, 1).astype("float32")
        if self._run_v4 is None:
            return class_bias(temper(self.run(self._run_model, batch), temperature("v3")), self.labels)
        # ensemble_pose: v3 and v4b together, weighted by each face's head turn (each model's confidence
        # made honest first with its own temperature, Step H)
        mirror = config.ENSEMBLE_MIRROR_AVERAGING
        weights = np.array([v3_weight(yaw) for yaw in (yaws or [None] * len(boxes))])[:, None]
        v3 = temper(self.run(self._run_model, batch, mirror), temperature("v3"))
        partner = temper(self.run(self._run_v4, batch, mirror), temperature(getattr(self, "partner_key", None)))
        self.last_parts = (v3, partner)            # each model's own answer: "do both models agree?" (Step H)
        result = weights * v3 + (1 - weights) * partner
        if getattr(self, "_run_v5", None) is not None:
            # three models: v3 keeps its head-turn weight, v5 gets V5_MIX_WEIGHT, the partner (v4b) the rest
            share = config.V5_MIX_WEIGHT
            v5 = temper(self.run(self._run_v5, batch, mirror), temperature("v5"))
            result = weights * v3 + (1 - weights - share) * partner + share * v5
        far =np.array([min(box[2], box[3]) < config.MIN_FACE_SIZE_EMOTION for box in boxes])
        if self._run_far is not None and far.any():
            # far faces (Part 2): FAR_MIX_WEIGHT_V3 x v3 + the rest x v4b (v4b learned small faces)
            mixed = config.FAR_MIX_WEIGHT_V3 * v3[far] + (1 - config.FAR_MIX_WEIGHT_V3) * self.run(self._run_far, batch[far], mirror)
            result[far] = mixed
        return class_bias(result, self.labels)

    @staticmethod
    def run(model, batch, mirror=None):
        """One model on a batch; with mirror averaging: normal + mirrored faces in ONE call, then the average.
        Using the compiled model avoids the ~90 ms overhead of model.predict() per call.
        mirror None = config.MIRROR_AVERAGING."""
        if not (config.MIRROR_AVERAGING if mirror is None else mirror):
            return model(batch).numpy()
        both = model(np.concatenate([batch, batch[:, :, ::-1, :]])).numpy()
        return (both[:len(batch)] + both[len(batch):]) / 2

    def top_emotion(self, probabilities):
        """Returns (emotion name, confidence %) for one row of probabilities."""
        index = int(np.argmax(probabilities))
        return self.labels[index], float(probabilities[index]) * 100


_CLAHE = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4))


def light_fix(face, mode=None):
    """Camera upgrade 3: CLAHE (local contrast) for dark or backlit faces, on the 48 x 48 face only (memory).
    mode (default config.CLAHE_MODE): "off" = as before, "dark" = only faces darker than CLAHE_DARK_BELOW,
    "always" = every face."""
    mode = mode or getattr(config, "CLAHE_MODE", "off")
    if mode == "off" or (mode == "dark" and face.mean() >= config.CLAHE_DARK_BELOW):
        return face
    return _CLAHE.apply(face.astype(np.uint8))


def eye_angle(points):
    """Head tilt in degrees from the two eye points (0 = eyes level)."""
    (right_x, right_y), (left_x, left_y) = points[0], points[1]
    return math.degrees(math.atan2(left_y - right_y, left_x - right_x))


def align_face(gray, box, points):
    """Face alignment (upgrade Step A): turns the area around the face so the eyes are level, then cuts
    the same box out. FER2013 faces are mostly upright, so my CNN knows upright faces best.
    Only a small area around the face is turned (fast); everything stays in memory."""
    x, y, w, h = box[:4]
    angle = eye_angle(points)
    if abs(angle) < config.ALIGN_MIN_DEGREES or abs(angle) > config.ALIGN_MAX_DEGREES:
        return gray[y:y+h, x:x+w]                  # already level (or the points look wrong): no change
    margin = max(w, h) // 4
    top, left = max(0, y - margin), max(0, x - margin)
    area = gray[top:min(gray.shape[0], y + h + margin), left:min(gray.shape[1], x + w + margin)]
    centre = (x + w / 2 - left, y + h / 2 - top)
    turn = cv2.getRotationMatrix2D(centre, angle, 1.0)
    area = cv2.warpAffine(area, turn, (area.shape[1], area.shape[0]), flags=cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_REPLICATE)
    return area[y - top:y - top + h, x - left:x - left + w]
