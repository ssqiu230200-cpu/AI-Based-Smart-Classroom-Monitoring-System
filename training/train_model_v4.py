# ============================================================
# SMART CLASSROOM - CNN V4 (upgrade Step G): my SAME CNN, trained once more
#
# The same architecture as v3 (48 x 48 grayscale, same layers, same speed). It starts from the trained v3
# weights (fine-tuning, like v3 started from v2) - v3 itself is only READ and never changed.
# What is new:
#   1. FER+ labels: 10 people voted on every FER2013 picture (github.com/microsoft/FERPlus); the model learns the
#      share of the votes ("soft labels"), e.g. 60% neutral / 40% sad, instead of one single label
#   2. Head-turn training: faces turned up to +-40 degrees (tools/models/pose_warp.py), rotated +-20 degrees, scaled,
#      darker / brighter, mirrored - so v4 learns faces that are not straight to the camera
#   3. Training faces straightened with YuNet's eye points (eye alignment, tools/datasets/prepare_ferplus.py)
# Validation = the SAME pictures as v3's validation; the best epoch is chosen there. The test set is used only at
# the end (tools/models/v4_compare.py).
#
#   python tools\datasets\prepare_ferplus.py     (once, about 5 minutes)
#   python train_model_v4.py            (about 2.5-3 hours on a 4-core laptop; can be continued after a stop)
# Output: emotion_model_v4_best.keras, results/model_v4/training_history.csv
# ============================================================

import os
import shutil
import sys
import time

import numpy as np
import tensorflow as tf
from tensorflow.keras.callbacks import BackupAndRestore, Callback, CSVLogger, EarlyStopping, ModelCheckpoint
from tensorflow.keras.models import load_model

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # project folder (config, core)

from tools.models.pose_warp import augment
from tools.datasets.prepare_ferplus import DATA, TEMP

START_MODEL = "models/emotion_model_v3_best.keras"      # read only
NEW_MODEL = "models/emotion_model_v4_best.keras"
RESULTS_DIR = os.path.join("results", "model_v4")
RESUME_DIR = os.path.join(TEMP, "resume")         # checkpoint to continue after a stop (deleted at the end)
EPOCHS = 30
BATCH_SIZE = 64


class AugmentedFaces(tf.keras.utils.PyDataset):
    """Training batches: new random head turn / rotation / light for every face in every epoch (memory only)."""

    def __init__(self, faces, soft, weights, seed=0, **kwargs):
        super().__init__(**kwargs)
        self.faces, self.soft, self.weights = faces, soft, weights
        self.rng = np.random.default_rng(seed)
        self.order = self.rng.permutation(len(faces))

    def __len__(self):
        return int(np.ceil(len(self.faces) / BATCH_SIZE))

    def __getitem__(self, index):
        pick = self.order[index * BATCH_SIZE:(index + 1) * BATCH_SIZE]
        batch = np.array([augment(self.faces[i], self.rng) for i in pick], np.float32) / 255.0
        return batch[..., None], self.soft[pick], self.weights[pick]

    def on_epoch_end(self):
        self.order = self.rng.permutation(len(self.faces))


class Timer(Callback):
    """Prints how long an epoch took and the expected end time."""

    def on_epoch_begin(self, epoch, logs=None):
        self.start = time.time()

    def on_epoch_end(self, epoch, logs=None):
        took = time.time() - self.start
        left = took * (EPOCHS - epoch - 1)
        print(f"\nEpoch {epoch + 1}: {took / 60:.1f} min, about {left / 3600:.1f} h left at most "
              f"(val_accuracy {logs.get('val_accuracy', 0):.4f})", flush=True)


def main():
    data = np.load(DATA)
    train_x, train_soft = data["train_x"], data["train_soft"]
    # Softer class weights, like v3: square root of "balanced", by each face's main (majority) emotion
    main_label = train_soft.argmax(axis=1)
    counts = np.bincount(main_label, minlength=7)
    class_weight = np.sqrt(len(main_label) / (7 * np.maximum(counts, 1)))
    weights = class_weight[main_label].astype(np.float32)
    print("Training faces per emotion (FER+ majority):", counts.tolist())

    usable = data["val_usable"]
    val_x = (data["val_x"][usable].astype(np.float32) / 255.0)[..., None]
    val_y = data["val_soft"][usable]

    model = load_model(START_MODEL, compile=False)
    steps = int(np.ceil(len(train_x) / BATCH_SIZE)) * EPOCHS
    schedule = tf.keras.optimizers.schedules.CosineDecay(initial_learning_rate=3e-4, decay_steps=steps, alpha=0.01)
    model.compile(optimizer=tf.keras.optimizers.Adam(learning_rate=schedule),
                  loss="categorical_crossentropy", metrics=["accuracy"])

    os.makedirs(RESULTS_DIR, exist_ok=True)
    callbacks = [
        BackupAndRestore(backup_dir=RESUME_DIR),                       # continue after a stop
        ModelCheckpoint(NEW_MODEL, monitor="val_accuracy", mode="max", save_best_only=True, verbose=1),
        EarlyStopping(monitor="val_accuracy", mode="max", patience=8, restore_best_weights=False),
        CSVLogger(os.path.join(RESULTS_DIR, "training_history.csv"), append=True),
        Timer(),
    ]
    model.fit(AugmentedFaces(train_x, train_soft, weights), validation_data=(val_x, val_y), epochs=EPOCHS,
              callbacks=callbacks, verbose=2)
    shutil.rmtree(RESUME_DIR, ignore_errors=True)                      # keep only the best model
    print(f"Done. Best model: {NEW_MODEL} (v3 unchanged: {START_MODEL})")


if __name__ == "__main__":
    main()
