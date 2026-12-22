# ============================================================
# SMART CLASSROOM - Upgrade Step G, part 1: data for v4 (FER2013 pictures + FER+ labels)
#
#   fer2013.csv     the original FER2013 file (pixels + emotion + Usage), downloaded with the Kaggle API
#   fer2013new.csv  FER+ (github.com/microsoft/FERPlus): 10 people voted again on every picture, same row order
#
# Steps:
#   1. FER+ votes -> my 7 emotions (contempt / unknown / not-a-face are dropped). Soft label = share of votes,
#      e.g. 6 neutral + 4 sad = 60% neutral / 40% sad. Pictures most people called "not a face" are left out.
#   2. v3's VALIDATION pictures (the first 10% of every emotion folder in dataset/FER2013/train, Keras' own rule) are found
#      in fer2013.csv by their pixels, so v4 is checked on the SAME pictures - neither v3 nor v4 trained on them.
#   3. Training faces are straightened with YuNet's eye points (eye alignment), as in the live system.
#   4. Test = FER2013 PublicTest + PrivateTest (the same 7,178 pictures as the dataset/FER2013/test folder).
# Saved to a TEMPORARY folder outside the project (deleted after training). No picture goes into the project.
#
#   python tools\datasets\prepare_ferplus.py           (about 5 minutes)
# ============================================================

import csv
import glob
import math
import os
import sys
import tempfile

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from models.detector import FaceDetector

TEMP = os.path.join(tempfile.gettempdir(), "sc_v4")
DATA = os.path.join(TEMP, "ferplus_data.npz")
MY_LABELS = ["angry", "disgust", "fear", "happy", "neutral", "sad", "surprise"]        # models/labels.json order
CSV_LABELS = ["angry", "disgust", "fear", "happy", "sad", "surprise", "neutral"]       # fer2013.csv numbers 0-6
FERPLUS_COLUMNS = {"neutral": "neutral", "happiness": "happy", "surprise": "surprise", "sadness": "sad",
                   "anger": "angry", "disgust": "disgust", "fear": "fear"}


def read_fer2013():
    with open(os.path.join("dataset", "FER2013", "fer2013.csv")) as f:      # FER2013 as one file (Kaggle)
        rows = list(csv.DictReader(f))
    faces = np.array([np.array(r["pixels"].split(), np.uint8).reshape(48, 48) for r in rows])
    labels = np.array([MY_LABELS.index(CSV_LABELS[int(r["emotion"])]) for r in rows])
    usage = np.array([r["Usage"] for r in rows])
    return faces, labels, usage


def read_ferplus(count):
    """Soft labels (count x 7, rows sum to 1) and a 'usable' flag per picture."""
    with open(os.path.join("dataset", "FERPlus", "fer2013new.csv")) as f:
        rows = list(csv.DictReader(f))
    if len(rows) != count:
        raise SystemExit(f"FER+ has {len(rows)} rows, fer2013.csv {count}: not the same file version")
    soft, usable = np.zeros((count, 7), np.float32), np.zeros(count, bool)
    for i, row in enumerate(rows):
        votes = np.zeros(7, np.float32)
        for column, emotion in FERPLUS_COLUMNS.items():
            votes[MY_LABELS.index(emotion)] = float(row[column])
        other = float(row["contempt"]) + float(row["unknown"]) + float(row["NF"])
        if votes.sum() > 0 and votes.max() >= other:         # most votes are one of my 7 emotions
            soft[i], usable[i] = votes / votes.sum(), True
    return soft, usable


def v3_validation_rows(faces, labels, usage):
    """The rows of fer2013.csv that v3 used for VALIDATION (matched by pixels, inside the same emotion)."""
    from tensorflow.keras.preprocessing.image import ImageDataGenerator
    generator = ImageDataGenerator(rescale=1.0 / 255, validation_split=0.10).flow_from_directory(
        "dataset/FER2013/train", subset="validation", target_size=(48, 48), color_mode="grayscale", shuffle=False)
    names = [os.path.join("dataset", "FER2013", "train", n) for n in generator.filenames]
    found, taken = [], set()
    for path in names:
        emotion = MY_LABELS.index(os.path.basename(os.path.dirname(path)))
        candidates = np.where((labels == emotion) & (usage == "Training"))[0]
        picture = cv2.imread(path, cv2.IMREAD_GRAYSCALE).astype(np.int16)
        distance = np.abs(faces[candidates].astype(np.int16) - picture).mean(axis=(1, 2))
        for index in candidates[np.argsort(distance)]:
            if index not in taken:                           # FER2013 has some identical pictures
                taken.add(int(index))
                found.append(int(index))
                break
    worst = max(np.abs(faces[found[i]].astype(np.int16) - cv2.imread(p, 0).astype(np.int16)).mean()
                for i, p in enumerate(names[:200]))
    print(f"v3 validation pictures found in fer2013.csv: {len(found)} of {len(names)} (pixel difference <= {worst:.1f})")
    return np.array(found)


def align(faces, detector):
    """Eye alignment: YuNet on an enlarged copy finds the eyes; the 48 x 48 face is turned so they are level."""
    out, turned = faces.copy(), 0
    for i, face in enumerate(faces):
        big = cv2.copyMakeBorder(cv2.resize(face, (192, 192), interpolation=cv2.INTER_CUBIC), 64, 64, 64, 64,
                                 cv2.BORDER_REPLICATE)
        found = detector.detect(cv2.cvtColor(big, cv2.COLOR_GRAY2BGR))
        if not found:
            continue
        points = detector.last_landmarks[int(np.argmax([b[2] * b[3] for b in found]))]
        (rx, ry), (lx, ly) = points[0], points[1]
        angle = math.degrees(math.atan2(ly - ry, lx - rx))
        if config.ALIGN_MIN_DEGREES <= abs(angle) <= config.ALIGN_MAX_DEGREES:
            matrix = cv2.getRotationMatrix2D((24, 24), angle, 1.0)
            out[i] = cv2.warpAffine(face, matrix, (48, 48), borderMode=cv2.BORDER_REPLICATE)
            turned += 1
    print(f"Eye alignment: {turned} of {len(faces)} training faces straightened")
    return out


def main():
    faces, labels, usage = read_fer2013()
    soft, usable = read_ferplus(len(faces))
    print(f"fer2013.csv: {len(faces)} pictures; FER+ usable: {usable.sum()}")
    validation = v3_validation_rows(faces, labels, usage)
    is_validation = np.zeros(len(faces), bool)
    is_validation[validation] = True
    train = np.where((usage == "Training") & ~is_validation & usable)[0]
    test = np.where(usage != "Training")[0]
    detector = FaceDetector("yunet")
    os.makedirs(TEMP, exist_ok=True)
    np.savez_compressed(
        DATA,
        train_x=align(faces[train], detector), train_soft=soft[train],
        val_x=faces[validation], val_label=labels[validation], val_soft=soft[validation], val_usable=usable[validation],
        test_x=faces[test], test_label=labels[test], test_soft=soft[test], test_usable=usable[test])
    print(f"train {len(train)} · validation {len(validation)} · test {len(test)} -> {DATA}")


if __name__ == "__main__":
    main()
