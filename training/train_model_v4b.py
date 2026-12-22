# ============================================================
# SMART CLASSROOM - CNN V4b (final upgrade Part 2): my SAME CNN, taught to read SMALL (far) faces
#
# Same architecture as v3 / v4 (48 x 48 grayscale). Starts from the trained v4 weights - v3 and v4 are only READ.
# Same as v4: FER+ labels (share of 10 people's votes), head turns up to +-40 deg, rotation, scale, light, mirror,
# eye-aligned training faces. NEW: about 60% of the faces are shown as a FAR camera sees them (tools/models/pose_warp.py
# low_resolution): made 16-40 px and enlarged to 48 again, sometimes a little blur, noise or JPEG compression.
# The best epoch is chosen on v3's validation pictures straight AND made small (20-36 px), because small faces are
# what v4b is for. Stops after about 1.5 hours at the latest. The test set is used only in tools/v4b_compare.py.
#
#   python tools\datasets\prepare_ferplus.py      (needs fer2013.csv + fer2013new.csv, about 5 minutes)
#   python train_model_v4b.py            (at most about 1.5 hours; can be continued after a stop)
# Output: emotion_model_v4b_best.keras, results/model_v4b/training_history.csv
# ============================================================

import os
import shutil
import sys
import time

import cv2
import numpy as np
import tensorflow as tf
from tensorflow.keras.callbacks import BackupAndRestore, Callback, CSVLogger, EarlyStopping, ModelCheckpoint
from tensorflow.keras.models import load_model

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # project folder (config, core)

from tools.models.pose_warp import augment
from tools.datasets.prepare_ferplus import DATA, TEMP

START_MODEL = "models/emotion_model_v4_best.keras"       # read only
NEW_MODEL = "models/emotion_model_v4b_best.keras"
RESULTS_DIR = os.path.join("results", "model_v4b")
RESUME_DIR = os.path.join(TEMP, "resume_v4b")
EPOCHS = 18
BATCH_SIZE = 64
LOW_RES_CHANCE = 0.6
TIME_LIMIT_MINUTES = 88                            # with the last epoch: about 1.5 hours at most


class AugmentedFaces(tf.keras.utils.PyDataset):
    """Training batches: new random head turn / rotation / light / FAR (low resolution) for every face, every epoch."""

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


class TimeLimit(Callback):
    """Prints the time per epoch and stops after TIME_LIMIT_MINUTES (the best model is already saved)."""

    def on_train_begin(self, logs=None):
        self.started = time.time()

    def on_epoch_begin(self, epoch, logs=None):
        self.epoch_start = time.time()

    def on_epoch_end(self, epoch, logs=None):
        took, total = (time.time() - self.epoch_start) / 60, (time.time() - self.started) / 60
        print(f"\nEpoch {epoch + 1}: {took:.1f} min, {total:.0f} min so far (val_accuracy "
              f"{logs.get('val_accuracy', 0):.4f})", flush=True)
        if total + took > TIME_LIMIT_MINUTES:
            print("Time limit reached - stopping (best model already saved).", flush=True)
            self.model.stop_training = True


def small(faces, seed=1):
    """The validation faces as a far camera sees them: 20-36 px, enlarged to 48 again (fixed seed)."""
    rng = np.random.default_rng(seed)
    out = []
    for face in faces:
        size = int(rng.integers(20, 37))
        out.append(cv2.resize(cv2.resize(face, (size, size), interpolation=cv2.INTER_AREA), (48, 48)))
    return np.array(out)


def main():
    data = np.load(DATA)
    train_x, train_soft = data["train_x"], data["train_soft"]
    main_label = train_soft.argmax(axis=1)
    counts = np.bincount(main_label, minlength=7)
    weights = np.sqrt(len(main_label) / (7 * np.maximum(counts, 1)))[main_label].astype(np.float32)

    usable = data["val_usable"]
    val_faces = data["val_x"][usable]
    val_x = (np.concatenate([val_faces, small(val_faces)]).astype(np.float32) / 255.0)[..., None]
    val_y = np.concatenate([data["val_soft"][usable]] * 2)

    model = load_model(START_MODEL, compile=False)
    steps = int(np.ceil(len(train_x) / BATCH_SIZE)) * EPOCHS
    schedule = tf.keras.optimizers.schedules.CosineDecay(initial_learning_rate=2e-4, decay_steps=steps, alpha=0.01)
    model.compile(optimizer=tf.keras.optimizers.Adam(learning_rate=schedule),
                  loss="categorical_crossentropy", metrics=["accuracy"])
    os.makedirs(RESULTS_DIR, exist_ok=True)
    callbacks = [
        BackupAndRestore(backup_dir=RESUME_DIR),
        ModelCheckpoint(NEW_MODEL, monitor="val_accuracy", mode="max", save_best_only=True, verbose=1),
        EarlyStopping(monitor="val_accuracy", mode="max", patience=5),
        CSVLogger(os.path.join(RESULTS_DIR, "training_history.csv"), append=True),
        TimeLimit(),
    ]
    model.fit(AugmentedFaces(train_x, train_soft, weights), validation_data=(val_x, val_y), epochs=EPOCHS,
              callbacks=callbacks, verbose=2)
    shutil.rmtree(RESUME_DIR, ignore_errors=True)
    print(f"Done. Best model: {NEW_MODEL} (v3 and v4 unchanged)")


if __name__ == "__main__":
    main()
