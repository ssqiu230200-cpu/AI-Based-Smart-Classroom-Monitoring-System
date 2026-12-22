# ============================================================
# SMART CLASSROOM - CNN v6b: v6-arch + side faces (KDEF 90 deg) + a bit more weight for angry
#
# Why: (1) side faces over 45 deg are read badly (KDEF 90 deg: 29.2% accuracy, results\side_faces), and KDEF has only
#   0 / 45 / 90 deg - training on 45 AND 90 deg together should also help the angles in between (50-70 deg).
#   (2) on my camera angry is often read as sad (tools\models\v6b_compare.py --part angry).
# Start: a COPY of v6-arch in memory (emotion_model_v6arch_best.keras is only READ, never changed).
# Data: EXACTLY the same as v6-arch (FER+ train + RAF-DB train + KDEF train people 0 + 45 deg), PLUS the KDEF full
#   profiles (FL / FR, ~90 deg) of the TRAINING people only (tools\datasets\prepare_kdef_profile.py). The 14 KDEF test
#   people are never used. Validation also gets the 90 deg photos of the 6 validation people (KDEF part).
# Balanced sampling as before, but angry is drawn ANGRY_WEIGHT times as often as the other emotions.
# Method: the same as v4c / v6-arch (train_model_v4c.py): augmentation, label smoothing 0.1, phase A + phase B,
#   best epoch by validation macro-F1. New file: emotion_model_v6b_best.keras.
#
#   python train_model_v6b.py --time     (about 5 minutes, trains nothing)
#   python train_model_v6b.py            (the training; --resume continues after a stop)
# ============================================================

import json
import os
import sys

import numpy as np
from tensorflow.keras.models import load_model

import train_model_v4c as base
from tools.datasets.prepare_kdef import SPLIT_FILE
from tools.datasets.prepare_kdef_profile import PROFILE_DATA

START_MODEL = "models/emotion_model_v6arch_best.keras"        # read only
ANGRY_WEIGHT = 1.3                                      # angry: 1.3 x as often as each other emotion
ANGRY = base.LABELS.index("angry")


class AngryBalanced(base.BalancedFaces):
    """Every emotion equally often, except angry: ANGRY_WEIGHT times as often."""

    def __init__(self, faces, soft, seed=0, steps=None, **kwargs):
        super().__init__(faces, soft, seed=seed, steps=steps, **kwargs)
        main = soft.argmax(axis=1)
        self.chance = np.where(main == ANGRY, self.chance * ANGRY_WEIGHT, self.chance)
        self._draw()


def start_model():
    """A COPY of v6-arch in memory - the v6-arch file is never changed."""
    return load_model(START_MODEL, compile=False)


_v6arch_data = base.load_data


def load_data():
    """v6-arch's data + the KDEF 90 deg faces: training people -> training, validation people -> validation."""
    train_x, train_soft, val, info = _v6arch_data()
    profile = dict(np.load(PROFILE_DATA))
    pt, pv = profile["part"] == "train", profile["part"] == "val"
    with open(SPLIT_FILE) as f:
        test_people = set(json.load(f)["test"])
    if set(profile["person"][pt | pv]) & test_people:                   # the 14 test people: never trained on
        raise SystemExit("a KDEF test person is in the training / validation data - stopped")
    eye = np.eye(7, dtype=np.float32)
    train_x = np.concatenate([train_x, profile["x"][pt]])
    train_soft = np.concatenate([train_soft, eye[profile["label"][pt]]]).astype(np.float32)
    kx, ky = val["KDEF"]
    val["KDEF"] = (np.concatenate([kx, profile["x"][pv]]), np.concatenate([ky, profile["label"][pv]]))
    info["train"]["KDEF 90 deg"] = int(pt.sum())
    info["per_emotion"] = np.bincount(train_soft.argmax(axis=1), minlength=7).tolist()
    info["validation"]["KDEF"] = len(val["KDEF"][1])
    info["angry_weight"] = ANGRY_WEIGHT
    return train_x, train_soft, val, info


base.NEW_MODEL = "models/emotion_model_v6b_best.keras"
base.RUN = "v6b"
base.RESULTS_DIR = os.path.join("results", "model_v6b")
base.PROTECTED = base.PROTECTED | {"emotion_model_v4c_best.keras", "emotion_model_v6arch_best.keras"}
base.START_MODEL = START_MODEL
base.start_model = start_model
base.load_data = load_data
base.BalancedFaces = AngryBalanced

if __name__ == "__main__":
    assert os.path.basename(base.NEW_MODEL) not in base.PROTECTED
    sys.exit(base.main())
