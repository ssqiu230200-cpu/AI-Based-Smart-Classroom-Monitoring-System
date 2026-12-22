# ============================================================
# SMART CLASSROOM - CNN v4c (model upgrade Step 2): fine-tuned from a COPY of v4b on THREE merged data sets
#
# Why: the live mix never says "fear" on KDEF (F1 0.0) and reads fear / angry / sad as neutral
#   (results\model_v4c\kdef_baseline.md). Method like arXiv 2604.20307: dataset merging + balanced training +
#   RandAugment-style augmentation, here as fine-tuning of my own CNN.
# Training data (TEST sets are never used here):
#   FER+ train (FER2013 pictures, share of 10 people's votes)   - tools\datasets\prepare_ferplus.py
#   RAF-DB train (official "train_" pictures minus 10% validation) - tools\datasets\prepare_raf_db.py
#   KDEF train people (50 people; straight + 45 deg)            - tools\datasets\prepare_kdef.py
# Validation (best epoch): FER+ validation + RAF-DB validation (each straight AND made small 20-36 px) + KDEF
#   validation people. Score = MEAN of the three data sets' macro-F1, so KDEF counts as much as FER+.
# Balanced training: every batch is drawn so each of the 7 emotions is seen equally often (fear, disgust too).
# Augmentation (new random choice for every face, every time): head turn (+-30 deg), rotation (+-15 deg),
#   zoom 0.9-1.1, shift, mirror, brightness, contrast, small blur, random erasing, and far faces
#   (made 20-36 px and enlarged again - our classroom faces are small, KDEF photos are big and clean).
# Loss: cross-entropy with label smoothing 0.1.
# Two phases: A) conv blocks 1-2 frozen, only blocks 3-4 + top layers learn (3 epochs, learning rate 5e-4)
#             B) all layers learn with a low learning rate (1e-4 -> 1e-6), early stopping on validation macro-F1.
# v3 / v4 / v4b / v5 are only READ. The new model is a NEW file: emotion_model_v4c_best.keras.
#
#   python train_model_v4c.py --time      (about 5 minutes: measures the time per epoch, trains nothing)
#   python train_model_v4c.py             (the training; can be continued with --resume after a stop)
# Output: emotion_model_v4c_best.keras, results\model_v4c\training_history_v4c.csv
# ============================================================

import argparse
import csv
import json
import os
import sys
import time

import cv2
import numpy as np
import tensorflow as tf
from sklearn.metrics import f1_score
from tensorflow.keras.models import load_model

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # project folder (config, core)

from tools.models.pose_warp import low_resolution, yaw_warp
from tools.datasets.prepare_ferplus import DATA, TEMP
from tools.datasets.prepare_kdef import KDEF_DATA
from tools.datasets.prepare_raf_db import RAF_DATA
from train_model_v4b import small

START_MODEL = "models/emotion_model_v4b_best.keras"          # read only
NEW_MODEL = "models/emotion_model_v4c_best.keras"
PROTECTED = {"emotion_model_v3_best.keras", "emotion_model_v4_best.keras", "emotion_model_v4b_best.keras",
             "emotion_model_v5_best.keras", "emotion_model_baseline.keras", "emotion_model_best.keras",
             "emotion_model_v2_best.keras"}
RESULTS_DIR = os.path.join("results", "model_v4c")
LABELS = ["angry", "disgust", "fear", "happy", "neutral", "sad", "surprise"]
RUN = "v4c"                              # name of the temporary resume files + history csv (v6-arch uses "v6arch")
BATCH_SIZE = 64
# conv blocks 1 and 2 (the first 12 layers of v4b) - frozen in phase A (found by name, so v6-arch can reuse it)
FROZEN_NAMES = {"conv2d", "batch_normalization", "conv2d_1", "batch_normalization_1", "max_pooling2d", "dropout",
                "conv2d_2", "batch_normalization_2", "conv2d_3", "batch_normalization_3", "max_pooling2d_1", "dropout_1"}
PHASE_A_EPOCHS, PHASE_B_EPOCHS = 3, 10
PHASE_A_LR, PHASE_B_LR = 5e-4, 1e-4
PATIENCE = 3                             # phase B stops after 3 epochs without a better validation macro-F1
LABEL_SMOOTHING = 0.1
SIZE = 48


# ---------------- augmentation (memory only) ----------------
def augment(face, rng):
    """One training face, randomly changed (RandAugment style: every change has its own chance and strength)."""
    face = face.astype(np.float32)
    if rng.random() < 0.5:
        face = yaw_warp(face, rng.uniform(-30, 30))                                # head turn
    matrix = cv2.getRotationMatrix2D((SIZE / 2, SIZE / 2), rng.uniform(-15, 15), rng.uniform(0.9, 1.1))
    matrix[:, 2] += rng.uniform(-0.08, 0.08, size=2) * SIZE                        # rotation, zoom, shift
    face = cv2.warpAffine(face, matrix, (SIZE, SIZE), borderMode=cv2.BORDER_REPLICATE)
    face = face * rng.uniform(0.6, 1.4)                                            # brightness
    if rng.random() < 0.5:
        mean = face.mean()
        face = (face - mean) * rng.uniform(0.7, 1.3) + mean                        # contrast
    face = np.clip(face, 0, 255)
    if rng.random() < 0.5:
        face = low_resolution(face, rng, smallest=20, largest=36)                  # far face (20-36 px)
    elif rng.random() < 0.2:
        face = cv2.GaussianBlur(face, (0, 0), rng.uniform(0.3, 1.0))               # small blur
    if rng.random() < 0.25:                                                         # random erasing
        h, w = int(rng.integers(8, 20)), int(rng.integers(8, 20))
        y, x = int(rng.integers(0, SIZE - h)), int(rng.integers(0, SIZE - w))
        face = face.copy()
        face[y:y + h, x:x + w] = rng.uniform(0, 255)
    if rng.random() < 0.5:
        face = face[:, ::-1]                                                        # mirror
    return face


class BalancedFaces(tf.keras.utils.PyDataset):
    """Training batches drawn so that each emotion is seen equally often (with replacement), new every epoch."""

    def __init__(self, faces, soft, seed=0, steps=None, **kwargs):
        super().__init__(**kwargs)
        self.faces, self.soft = faces, soft
        main = soft.argmax(axis=1)
        counts = np.bincount(main, minlength=7)
        self.chance = (1.0 / counts[main]) / 7                                      # every emotion: 1/7 of the draws
        self.steps = steps or int(np.ceil(len(faces) / BATCH_SIZE))
        self.rng = np.random.default_rng(seed)
        self._draw()

    def _draw(self):
        self.order = self.rng.choice(len(self.faces), self.steps * BATCH_SIZE, p=self.chance / self.chance.sum())

    def __len__(self):
        return self.steps

    def __getitem__(self, index):
        pick = self.order[index * BATCH_SIZE:(index + 1) * BATCH_SIZE]
        batch = np.array([augment(self.faces[i], self.rng) for i in pick], np.float32) / 255.0
        return batch[..., None], self.soft[pick]

    def on_epoch_end(self):
        self._draw()


# ---------------- data ----------------
def load_data():
    fer, raf, kdef = (dict(np.load(p)) for p in (DATA, RAF_DATA, KDEF_DATA))
    kt, kv = kdef["part"] == "train", kdef["part"] == "val"
    eye = np.eye(7, dtype=np.float32)
    train_x = np.concatenate([fer["train_x"], raf["train_x"], kdef["x"][kt]])
    train_soft = np.concatenate([fer["train_soft"], raf["train_soft"], eye[kdef["label"][kt]]]).astype(np.float32)
    usable = fer["val_usable"]
    fer_val, raf_val = fer["val_x"][usable], raf["val_x"]
    val = {"FER+": (np.concatenate([fer_val, small(fer_val)]), np.tile(fer["val_soft"][usable].argmax(axis=1), 2)),
           "RAF-DB": (np.concatenate([raf_val, small(raf_val, seed=2)]), np.tile(raf["val_label"], 2)),
           "KDEF": (kdef["x"][kv], kdef["label"][kv])}
    info = {"train": {"FER+": len(fer["train_x"]), "RAF-DB": len(raf["train_x"]), "KDEF": int(kt.sum())},
            "per_emotion": np.bincount(train_soft.argmax(axis=1), minlength=7).tolist(),
            "validation": {k: len(v[1]) for k, v in val.items()}}
    return train_x, train_soft, val, info


class Validation(tf.keras.callbacks.Callback):
    """After every epoch: macro-F1 per validation set, their MEAN = val_macro_f1. Keeps the best model over BOTH
    phases (saved to NEW_MODEL) and the last state (for --resume). Early stopping in phase B."""

    def __init__(self, val, state, phase):
        super().__init__()
        self.val = {k: ((x.astype(np.float32) / 255.0)[..., None], y) for k, (x, y) in val.items()}
        self.state, self.phase = state, phase

    def on_epoch_begin(self, epoch, logs=None):
        self.started = time.time()

    def on_epoch_end(self, epoch, logs=None):
        row = {"phase": self.phase, "epoch": self.state["epochs_done"][self.phase] + 1,
               "loss": round(float(logs.get("loss", 0)), 4)}
        f1s = []
        for name, (x, y) in self.val.items():
            per = f1_score(y, self.model.predict(x, batch_size=512, verbose=0).argmax(axis=1), average=None, labels=range(7))
            f1s.append(per.mean())
            row[f"{name}_macro_f1"] = round(100 * float(per.mean()), 2)
            row[f"{name}_fear_f1"] = round(100 * float(per[2]), 1)
            row[f"{name}_disgust_f1"] = round(100 * float(per[1]), 1)
        score = 100 * float(np.mean(f1s))
        row["val_macro_f1"], row["minutes"] = round(score, 2), round((time.time() - self.started) / 60, 1)
        self.state["epochs_done"][self.phase] += 1
        if score > self.state["best"]:
            assert os.path.basename(NEW_MODEL) not in PROTECTED
            self.state["best"], self.state["best_epoch"], self.state["stale"] = score, f"{self.phase}{row['epoch']}", 0
            self.model.save(NEW_MODEL)
            row["saved"] = "best"
        elif self.phase == "B":
            self.state["stale"] += 1
            if self.state["stale"] >= PATIENCE:
                self.model.stop_training = True
                row["saved"] = "early stop"
        self.model.save(os.path.join(TEMP, f"{RUN}_last.keras"))                  # for --resume
        with open(os.path.join(TEMP, f"{RUN}_state.json"), "w") as f:
            json.dump(self.state, f)
        path = os.path.join(RESULTS_DIR, f"training_history_{RUN}.csv")
        new = not os.path.exists(path)
        with open(path, "a", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(row))
            if new:
                writer.writeheader()
            writer.writerow(row)
        print(f"\n[{self.phase}{row['epoch']}] {row['minutes']} min | val macro-F1 {score:.2f} (best "
              f"{self.state['best']:.2f} at {self.state['best_epoch']}) | " + " | ".join(
                  f"{k} F1 {row[k + '_macro_f1']} fear {row[k + '_fear_f1']} disgust {row[k + '_disgust_f1']}"
                  for k in self.val), flush=True)


def start_model():
    """The model training starts from: a COPY of v4b in memory (the v4b file is never changed)."""
    return load_model(START_MODEL, compile=False)


def prepare(model, phase, steps_per_epoch):
    for layer in model.layers:
        layer.trainable = phase == "B" or layer.name not in FROZEN_NAMES
    if phase == "A":
        rate = PHASE_A_LR
    else:
        rate = tf.keras.optimizers.schedules.CosineDecay(PHASE_B_LR, steps_per_epoch * PHASE_B_EPOCHS, alpha=0.01)
    model.compile(optimizer=tf.keras.optimizers.Adam(learning_rate=rate),
                  loss=tf.keras.losses.CategoricalCrossentropy(label_smoothing=LABEL_SMOOTHING), metrics=["accuracy"])


def time_epochs(train_x, train_soft, val, info):
    """Measures seconds per batch in both phases (+ validation time) and estimates the whole training."""
    steps_full = int(np.ceil(len(train_x) / BATCH_SIZE))
    result = {"data": info, "steps_per_epoch": steps_full}
    for phase in ("A", "B"):
        model = start_model()
        prepare(model, phase, steps_full)
        data = BalancedFaces(train_x, train_soft, steps=50)
        times = []

        class Clock(tf.keras.callbacks.Callback):
            def on_train_batch_begin(self, batch, logs=None):
                self.t = time.perf_counter()

            def on_train_batch_end(self, batch, logs=None):
                times.append(time.perf_counter() - self.t)

        start = time.perf_counter()
        model.fit(data, epochs=1, verbose=0, callbacks=[Clock()])
        wall = time.perf_counter() - start
        per_batch = wall / 50 if len(times) < 20 else float(np.median(times[10:])) * (wall / sum(times))
        result[f"phase_{phase}_seconds_per_batch"] = round(per_batch, 3)
        result[f"phase_{phase}_minutes_per_epoch"] = round(per_batch * steps_full / 60, 1)
    model_val = start_model()
    start = time.perf_counter()
    for x, _ in val.values():
        model_val.predict((x.astype(np.float32) / 255.0)[..., None], batch_size=512, verbose=0)
    result["validation_minutes"] = round((time.perf_counter() - start) / 60, 1)
    a = result["phase_A_minutes_per_epoch"] + result["validation_minutes"]
    b = result["phase_B_minutes_per_epoch"] + result["validation_minutes"]
    result["estimate_minutes_all_epochs"] = round(PHASE_A_EPOCHS * a + PHASE_B_EPOCHS * b)
    result["estimate_minutes_typical"] = round(PHASE_A_EPOCHS * a + 6 * b)      # early stop usually ~6 B epochs
    print(json.dumps(result, indent=2))
    with open(os.path.join(RESULTS_DIR, f"{RUN}_epoch_timing.json"), "w") as f:
        json.dump(result, f, indent=2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--time", action="store_true", help="measure the time per epoch only (nothing is trained)")
    parser.add_argument("--resume", action="store_true", help="continue after a stop")
    args = parser.parse_args()
    os.makedirs(RESULTS_DIR, exist_ok=True)
    train_x, train_soft, val, info = load_data()
    print(f"Training faces: {info['train']} per emotion {info['per_emotion']}; validation {info['validation']}", flush=True)
    if args.time:
        return time_epochs(train_x, train_soft, val, info)

    state_path, last_path = os.path.join(TEMP, f"{RUN}_state.json"), os.path.join(TEMP, f"{RUN}_last.keras")
    if args.resume and os.path.exists(state_path):
        with open(state_path) as f:
            state = json.load(f)
        model = load_model(last_path, compile=False)
        print(f"Resuming: {state}", flush=True)
    else:
        state = {"epochs_done": {"A": 0, "B": 0}, "best": -1.0, "best_epoch": None, "stale": 0}
        model = start_model()                                             # a COPY in memory - v4b file unchanged
    steps = int(np.ceil(len(train_x) / BATCH_SIZE))
    data = BalancedFaces(train_x, train_soft, seed=sum(state["epochs_done"].values()))
    for phase, epochs in (("A", PHASE_A_EPOCHS), ("B", PHASE_B_EPOCHS)):
        left = epochs - state["epochs_done"][phase]
        if left <= 0 or (phase == "B" and state["stale"] >= PATIENCE):
            continue
        prepare(model, phase, steps)
        print(f"Phase {phase}: {left} epoch(s)", flush=True)
        model.fit(data, epochs=left, verbose=2, callbacks=[Validation(val, state, phase)])
    print(f"Done. Best: {NEW_MODEL} (epoch {state['best_epoch']}, val macro-F1 {state['best']:.2f}). "
          "v3, v4, v4b and v5 unchanged.", flush=True)
    for path in (state_path, last_path):                                   # temporary resume files
        if os.path.exists(path):
            os.remove(path)


if __name__ == "__main__":
    main()
