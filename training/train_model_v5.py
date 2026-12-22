# ============================================================
# SMART CLASSROOM - CNN V5 (RAF-DB Part 2): my SAME CNN, fine-tuned from v4b on FER+ train + RAF-DB train
#
# Same architecture as v3 / v4 / v4b (48 x 48 grayscale). Starts from the trained v4b weights - v3, v4 and v4b are
# only READ, never changed.
# Training data: FER+ train (FER2013 pictures, share of 10 people's votes, eye-aligned) + RAF-DB train (official
#   "train_" pictures, one label each, prepared like the live system: YuNet crop, eyes level).
# Same augmentations as v4b: head turn up to +-40 deg, rotation, scale, light, mirror, and ~60% far / small faces.
# Class weights: square root of "balanced" over both data sets together (fear, disgust and surprise are rare).
# Best epoch = highest macro-F1 on the validation faces (FER+ validation + 10% of RAF-DB train), straight AND made
#   small (20-36 px) - macro-F1 so the rare emotions count as much as happy. Early stopping, ~1.5 hours at most.
# The RAF-DB and FER2013 TEST sets are used only in tools/v5_compare.py.
#
#   python tools\datasets\prepare_ferplus.py      (needs fer2013.csv + fer2013new.csv)
#   python tools\datasets\prepare_raf_db.py       (needs dataset\RAF-DB)
#   python train_model_v5.py             (at most about 1.5 hours; can be continued after a stop)
# Output: emotion_model_v5_best.keras, results/model_v5/training_history.csv
# ============================================================

import os
import shutil
import sys
import time

import numpy as np
import tensorflow as tf
from sklearn.metrics import f1_score
from tensorflow.keras.callbacks import BackupAndRestore, Callback, CSVLogger, EarlyStopping, ModelCheckpoint
from tensorflow.keras.models import load_model

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # project folder (config, core)

from tools.models.pose_warp import augment
from tools.datasets.prepare_ferplus import DATA, TEMP
from tools.datasets.prepare_raf_db import RAF_DATA
from train_model_v4b import small

START_MODEL = "models/emotion_model_v4b_best.keras"      # read only
NEW_MODEL = "models/emotion_model_v5_best.keras"
RESULTS_DIR = os.path.join("results", "model_v5")
RESUME_DIR = os.path.join(TEMP, "resume_v5")
EPOCHS = 12
BATCH_SIZE = 64
LOW_RES_CHANCE = 0.6
TIME_LIMIT_MINUTES = 85                            # with the last epoch: about 1.5 hours at most


class AugmentedFaces(tf.keras.utils.PyDataset):
    """Training batches: new random head turn / rotation / light / far (low resolution) for every face, every epoch."""

    def __init__(self, faces, soft, weights, seed=0, **kwargs):
        super().__init__(**kwargs)
        self.faces, self.soft, self.weights = faces, soft, weights
        self.rng = np.random.default_rng(seed)
        self.order = self.rng.permutation(len(faces))

    def __len__(self):
        return int(np.ceil(len(self.faces) / BATCH_SIZE))

    def __getitem__(self, index):
        pick = self.order[index * BATCH_SIZE:(index + 1) * BATCH_SIZE]
        batch = np.array([augment(self.faces[i], self.rng, low_res_chance=LOW_RES_CHANCE) for i in pick],
                         np.float32) / 255.0
        return batch[..., None], self.soft[pick], self.weights[pick]

    def on_epoch_end(self):
        self.order = self.rng.permutation(len(self.faces))


class MacroF1(Callback):
    """After every epoch: macro-F1 on the validation faces -> logs['val_macro_f1'] (used to keep the best epoch)."""

    def __init__(self, faces, truth):
        super().__init__()
        self.faces, self.truth = faces, truth

    def on_epoch_end(self, epoch, logs=None):
        predicted = self.model.predict(self.faces, batch_size=512, verbose=0).argmax(axis=1)
        logs["val_macro_f1"] = f1_score(self.truth, predicted, average="macro")


class TimeLimit(Callback):
    """Prints the time per epoch and stops after TIME_LIMIT_MINUTES (the best model is already saved)."""

    def on_train_begin(self, logs=None):
        self.started = time.time()

    def on_epoch_begin(self, epoch, logs=None):
        self.epoch_start = time.time()

    def on_epoch_end(self, epoch, logs=None):
        took, total = (time.time() - self.epoch_start) / 60, (time.time() - self.started) / 60
        print(f"\nEpoch {epoch + 1}: {took:.1f} min, {total:.0f} min so far (val_macro_f1 "
              f"{logs.get('val_macro_f1', 0):.4f}, val_accuracy {logs.get('val_accuracy', 0):.4f})", flush=True)
        if total + took > TIME_LIMIT_MINUTES:
            print("Time limit reached - stopping (best model already saved).", flush=True)
            self.model.stop_training = True


def main():
    fer, raf = np.load(DATA), np.load(RAF_DATA)
    train_x = np.concatenate([fer["train_x"], raf["train_x"]])
    train_soft = np.concatenate([fer["train_soft"], raf["train_soft"]]).astype(np.float32)
    main_label = train_soft.argmax(axis=1)
    counts = np.bincount(main_label, minlength=7)
    weights = np.sqrt(len(main_label) / (7 * np.maximum(counts, 1)))[main_label].astype(np.float32)
    print(f"Training faces: FER+ {len(fer['train_x'])} + RAF-DB {len(raf['train_x'])} = {len(train_x)}; "
          f"per emotion {counts.tolist()}", flush=True)

    usable = fer["val_usable"]
    fer_val, raf_val = fer["val_x"][usable], raf["val_x"]
    val_faces = np.concatenate([fer_val, small(fer_val), raf_val, small(raf_val, seed=2)])
    val_soft = np.concatenate([fer["val_soft"][usable]] * 2 + [np.eye(7, dtype=np.float32)[raf["val_label"]]] * 2)
    val_x = (val_faces.astype(np.float32) / 255.0)[..., None]
    print(f"Validation faces: FER+ {len(fer_val)} + RAF-DB {len(raf_val)} (each straight and small)", flush=True)

    model = load_model(START_MODEL, compile=False)
    steps = int(np.ceil(len(train_x) / BATCH_SIZE)) * EPOCHS
    schedule = tf.keras.optimizers.schedules.CosineDecay(initial_learning_rate=2e-4, decay_steps=steps, alpha=0.01)
    model.compile(optimizer=tf.keras.optimizers.Adam(learning_rate=schedule),
                  loss="categorical_crossentropy", metrics=["accuracy"])
    os.makedirs(RESULTS_DIR, exist_ok=True)
    callbacks = [
        MacroF1(val_x, val_soft.argmax(axis=1)),          # first, so the next callbacks see val_macro_f1
        BackupAndRestore(backup_dir=RESUME_DIR),
        ModelCheckpoint(NEW_MODEL, monitor="val_macro_f1", mode="max", save_best_only=True, verbose=1),
        EarlyStopping(monitor="val_macro_f1", mode="max", patience=4),
        CSVLogger(os.path.join(RESULTS_DIR, "training_history.csv"), append=True),
        TimeLimit(),
    ]
    model.fit(AugmentedFaces(train_x, train_soft, weights), validation_data=(val_x, val_soft), epochs=EPOCHS,
              callbacks=callbacks, verbose=2)
    shutil.rmtree(RESUME_DIR, ignore_errors=True)
    print(f"Done. Best model: {NEW_MODEL} (v3, v4 and v4b unchanged)")


if __name__ == "__main__":
    main()
