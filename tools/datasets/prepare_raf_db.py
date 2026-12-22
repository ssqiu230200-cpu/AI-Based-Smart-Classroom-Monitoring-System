# ============================================================
# SMART CLASSROOM - RAF-DB Part 2, data for v5: RAF-DB TRAIN faces prepared like the live system
#
# Official split: only "train_" pictures are used for training / validation. The RAF-DB test set is NOT touched
# (it is used only in tools/models/v5_compare.py). 10% of every emotion of RAF-DB train is kept aside as validation
# (fixed seed), so the best epoch is chosen without the test set.
# Each face: YuNet box + 5 points (current live crop, no extra margin - check B), eyes level, grayscale 48 x 48
# (whole aligned picture if YuNet finds nothing). Labels mapped to my order (tools/datasets/raf_db_test.py RAF_TO_MINE).
#
# Saved to a TEMPORARY folder outside the project (deleted after training). No picture goes into the project.
# RAF-DB licence: academic, non-commercial use only - never share these faces.
#
#   python tools\datasets\prepare_raf_db.py          (about 2 minutes)
# ============================================================

import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from tools.datasets.prepare_ferplus import TEMP
from tools.datasets.raf_db_test import RAF_DIR, live_face, read_labels

RAF_DATA = os.path.join(TEMP, "raf_train_data.npz")
VALIDATION_SHARE = 0.10


def main():
    rows = read_labels("train")
    labels = np.array([label for _, label in rows])
    detector = cv2.FaceDetectorYN_create(config.YUNET_PATH, "", (200, 200), score_threshold=config.YUNET_SCORE_THRESHOLD)
    faces, found = [], 0
    for name, _ in rows:
        face, _, ok = live_face(detector, cv2.imread(os.path.join(RAF_DIR, "aligned", name)))   # memory only
        faces.append(face)
        found += ok
    faces = np.array(faces)

    rng = np.random.default_rng(0)
    is_val = np.zeros(len(rows), bool)
    for emotion in range(7):
        members = np.where(labels == emotion)[0]
        is_val[rng.choice(members, int(round(len(members) * VALIDATION_SHARE)), replace=False)] = True
    one_hot = np.eye(7, dtype=np.float32)[labels]                    # RAF-DB basic set: one label per face
    os.makedirs(TEMP, exist_ok=True)
    np.savez_compressed(RAF_DATA, train_x=faces[~is_val], train_soft=one_hot[~is_val],
                        val_x=faces[is_val], val_label=labels[is_val])
    print(f"RAF-DB train: {len(rows)} faces, YuNet found {found} ({100 * found / len(rows):.1f}%); "
          f"train {int((~is_val).sum())} · validation {int(is_val.sum())} -> {RAF_DATA}")
    print("Per emotion (train / validation):",
          {config_label: (int(((labels == i) & ~is_val).sum()), int(((labels == i) & is_val).sum()))
           for i, config_label in enumerate(["angry", "disgust", "fear", "happy", "neutral", "sad", "surprise"])})


if __name__ == "__main__":
    main()
