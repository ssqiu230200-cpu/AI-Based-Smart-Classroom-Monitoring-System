# ============================================================
# SMART CLASSROOM - v6b data: the KDEF full-profile photos (FL / FR, ~90 deg) prepared like the live system
#
# Same face crop as tools/datasets/prepare_kdef.py (YuNet box + 5 points -> eyes level -> grayscale 48 x 48) and the SAME
# person split (results\model_v4c\kdef_split.json, fixed seed): train / validation people only are used for
# training; the 14 TEST people are kept only for the final test (tools/models/v6b_compare.py), never for training.
# A photo where YuNet finds no face is left out (the live system would not classify it either) and counted.
#
# Privacy / licence: photos are read into memory only; the 48 x 48 arrays go to the TEMPORARY folder outside the
# project (deleted after training). No KDEF photo is copied into the project, shown or uploaded.
#
#   python tools\datasets\prepare_kdef_profile.py        (about 2 minutes)
# Output: %TEMP%\sc_v4\kdef_profile_data.npz, results\model_v6b\kdef_profile_counts.md
# ============================================================

import json
import os
import sys
from collections import Counter

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from tools.datasets.prepare_ferplus import TEMP
from tools.datasets.prepare_kdef import KDEF_TO_MINE, SPLIT_FILE, read_names
from tools.datasets.raf_db_test import LABELS, live_face

PROFILE_DATA = os.path.join(TEMP, "kdef_profile_data.npz")
OUT = os.path.join(config.BASE_DIR, "results", "model_v6b")
PROFILE_ANGLES = ("FL", "FR")


def main():
    with open(SPLIT_FILE) as f:
        saved = json.load(f)
    split = {p: part for part in ("train", "val", "test") for p in saved[part]}
    rows, _ = read_names()
    detector = cv2.FaceDetectorYN_create(config.YUNET_PATH, "", (200, 200), score_threshold=config.YUNET_SCORE_THRESHOLD)
    faces, labels, angles, persons, parts, yaws = [], [], [], [], [], []
    not_found = Counter()
    for path, _, person, emotion, angle in rows:
        if angle not in PROFILE_ANGLES:
            continue
        picture = cv2.imread(path)                                   # memory only
        if picture is None:
            continue
        face, yaw, found = live_face(detector, picture)
        if not found:
            not_found[split[person]] += 1
            continue
        faces.append(face)
        labels.append(LABELS.index(KDEF_TO_MINE[emotion]))
        angles.append(angle)
        persons.append(person)
        parts.append(split[person])
        yaws.append(np.nan if yaw is None else yaw)
    labels, parts = np.array(labels), np.array(parts)
    os.makedirs(TEMP, exist_ok=True)
    np.savez_compressed(PROFILE_DATA, x=np.array(faces, np.uint8), label=labels, angle=np.array(angles),
                        person=np.array(persons), part=parts, yaw=np.array(yaws, np.float32))
    lines = ["# KDEF full profiles (FL / FR, ~90 deg) for v6b", "",
             "Made by `tools/datasets/prepare_kdef_profile.py`. Numbers only - no KDEF photo is copied, shown or uploaded.",
             "Same person split as v4c / v6-arch (`results/model_v4c/kdef_split.json`).", "",
             f"YuNet found no face (left out): train {not_found['train']}, val {not_found['val']}, "
             f"test {not_found['test']}", "", "| Emotion | train | val | test (never trained) |", "|---|---|---|---|"]
    for i, emotion in enumerate(LABELS):
        lines.append(f"| {emotion} | " + " | ".join(str(int(((labels == i) & (parts == p)).sum()))
                                                    for p in ("train", "val", "test")) + " |")
    lines.append("| **all** | " + " | ".join(str(int((parts == p).sum())) for p in ("train", "val", "test")) + " |")
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "kdef_profile_counts.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
