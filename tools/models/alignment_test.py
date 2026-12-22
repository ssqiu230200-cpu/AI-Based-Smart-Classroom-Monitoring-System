# ============================================================
# SMART CLASSROOM - Upgrade Step A: does face alignment help my CNN on tilted faces?
# Takes FER2013 TEST faces (public dataset, never classroom data), tilts them by 0 / 10 / 20 / 30
# degrees, finds the face and its eye points with YuNet (as in the live system), then lets my CNN (v3)
# classify each face twice: as it is, and after face alignment (eyes made level).
# Everything happens in memory; no picture is saved.
#
#   python tools\models\alignment_test.py            (about 5 minutes)
# Output: results\alignment_test.json
# ============================================================

import glob
import json
import os
import random
import sys
import time

import cv2
import numpy as np
from sklearn.metrics import f1_score

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from models.classifier import EmotionClassifier
from models.detector import FaceDetector

TILTS = [0, 10, 20, 30]
PER_EMOTION = 200                   # 200 test faces per emotion (disgust has only 111)
OUTPUT = os.path.join("results", "alignment_test.json")


def sample_faces(labels, seed=0):
    """(path, emotion index) pairs, the same sample every run."""
    random.seed(seed)
    faces = []
    for index, emotion in enumerate(labels):
        paths = sorted(glob.glob(os.path.join("dataset", "FER2013", "test", emotion, "*.jpg")))
        faces += [(path, index) for path in random.sample(paths, min(PER_EMOTION, len(paths)))]
    return faces


def tilted_picture(path, tilt):
    """The 48x48 face made bigger (like a face seen by the camera) and turned by tilt degrees."""
    gray = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
    big = cv2.resize(gray, (192, 192), interpolation=cv2.INTER_CUBIC)
    big = cv2.copyMakeBorder(big, 64, 64, 64, 64, cv2.BORDER_REPLICATE)
    if tilt:
        turn = cv2.getRotationMatrix2D((160, 160), tilt, 1.0)
        big = cv2.warpAffine(big, turn, (320, 320), borderMode=cv2.BORDER_REPLICATE)
    return cv2.cvtColor(big, cv2.COLOR_GRAY2BGR)


def main():
    print("Loading my CNN (v3) and YuNet...")
    classifier = EmotionClassifier()
    detector = FaceDetector("yunet")
    faces = sample_faces(classifier.labels)
    rng = random.Random(1)
    signs = [rng.choice((-1, 1)) for _ in faces]                 # half tilted left, half right
    report = {"model": os.path.basename(config.MODEL_PATH), "faces": len(faces),
              "mirror_averaging": config.MIRROR_AVERAGING, "tilts": []}
    start = time.time()
    for tilt in TILTS:
        truth, plain, aligned, missed = [], [], [], 0
        for (path, label), sign in zip(faces, signs):
            picture = tilted_picture(path, sign * tilt)
            boxes = detector.detect(picture)
            if not boxes:
                missed += 1
                continue
            best = max(range(len(boxes)), key=lambda i: boxes[i][2] * boxes[i][3])
            box, points = boxes[best], detector.last_landmarks[best]
            truth.append(label)
            plain.append(int(np.argmax(classifier.predict(picture, [box])[0])))
            aligned.append(int(np.argmax(classifier.predict(picture, [box], [points])[0])))
        row = {"tilt": tilt, "found": len(truth), "missed": missed,
               "accuracy_plain": round(100 * float(np.mean(np.array(plain) == truth)), 1),
               "accuracy_aligned": round(100 * float(np.mean(np.array(aligned) == truth)), 1),
               "macro_f1_plain": round(100 * f1_score(truth, plain, average="macro"), 1),
               "macro_f1_aligned": round(100 * f1_score(truth, aligned, average="macro"), 1)}
        report["tilts"].append(row)
        print(f"tilt {tilt:2} deg: faces found {row['found']}/{len(faces)} | accuracy {row['accuracy_plain']}% "
              f"-> {row['accuracy_aligned']}% aligned | macro-F1 {row['macro_f1_plain']}% -> "
              f"{row['macro_f1_aligned']}%  ({time.time() - start:.0f} s)")
    os.makedirs("results", exist_ok=True)
    with open(OUTPUT, "w") as f:
        json.dump(report, f, indent=2)
    print(f"Saved {OUTPUT}")


if __name__ == "__main__":
    main()
