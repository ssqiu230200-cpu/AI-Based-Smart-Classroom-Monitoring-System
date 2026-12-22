# ============================================================
# SMART CLASSROOM - how many faces per emotion are in each of my 4 datasets (train / test)
# Counts file names and label files only: no picture is opened, copied or shown.
#   FER2013  dataset\FER2013\train|test\<emotion>\*.jpg       (v3 was trained on these)
#   FER+     dataset\FERPlus\fer2013new.csv                   (the same FER2013 pictures, 10 new votes each)
#   RAF-DB   dataset\RAF-DB\EmoLabel\list_patition_label.txt  (official train / test split)
#   KDEF     dataset\KDEF\<session+person>\*.JPG              (split by PERSON: 14 test people never trained)
#
#   python tools\datasets\dataset_counts.py    -> results\datasets.json (used by dataset\README.md and the AI Model page)
# ============================================================

import csv
import glob
import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config

LABELS = ["angry", "disgust", "fear", "happy", "neutral", "sad", "surprise"]
DATASET = os.path.join(config.BASE_DIR, "dataset")
OUT = os.path.join(config.BASE_DIR, "results", "datasets.json")
FERPLUS_COLUMNS = {"anger": "angry", "disgust": "disgust", "fear": "fear", "happiness": "happy",
                   "neutral": "neutral", "sadness": "sad", "surprise": "surprise"}
RAF_TO_MINE = {1: "surprise", 2: "fear", 3: "disgust", 4: "happy", 5: "sad", 6: "angry", 7: "neutral"}
KDEF_TO_MINE = {"AN": "angry", "DI": "disgust", "AF": "fear", "HA": "happy", "NE": "neutral", "SA": "sad", "SU": "surprise"}


def fer2013():
    return {part: {e: len(glob.glob(os.path.join(DATASET, "FER2013", part, e, "*.jpg"))) for e in LABELS}
            for part in ("train", "test")}


def ferplus():
    """Main emotion = most votes among my 7 (pictures where contempt / unknown / not-a-face win are left out)."""
    counts = {"train": Counter(), "test": Counter()}
    with open(os.path.join(DATASET, "FERPlus", "fer2013new.csv")) as f:
        for row in csv.DictReader(f):
            votes = {mine: float(row[col]) for col, mine in FERPLUS_COLUMNS.items()}
            other = float(row["contempt"]) + float(row["unknown"]) + float(row["NF"])
            best = max(votes, key=votes.get)
            if votes[best] > 0 and votes[best] >= other and max(votes.values()) >= other:
                counts["train" if row["Usage"] == "Training" else "test"][best] += 1
    return {part: {e: counts[part][e] for e in LABELS} for part in counts}


def raf_db():
    counts = {"train": Counter(), "test": Counter()}
    with open(os.path.join(DATASET, "RAF-DB", "EmoLabel", "list_patition_label.txt")) as f:
        for line in f:
            if line.strip():
                name, number = line.split()
                counts["train" if name.startswith("train_") else "test"][RAF_TO_MINE[int(number)]] += 1
    return {part: {e: counts[part][e] for e in LABELS} for part in counts}


def kdef():
    """train = train + validation people, test = the 14 test people (results/model_v4c/kdef_split.json)."""
    with open(os.path.join(config.BASE_DIR, "results", "model_v4c", "kdef_split.json")) as f:
        test_people = set(json.load(f)["test"])
    counts = {"train": Counter(), "test": Counter()}
    angles = Counter()
    for path in glob.glob(os.path.join(DATASET, "KDEF", "*", "*.[Jj][Pp][Gg]")):
        name = os.path.basename(path).upper()
        person, emotion, angle = name[1:4], name[4:6], name[6:-4]
        if emotion not in KDEF_TO_MINE:
            continue
        counts["test" if person in test_people else "train"][KDEF_TO_MINE[emotion]] += 1
        angles[{"S": "0", "HL": "45", "HR": "45", "FL": "90", "FR": "90"}.get(angle, "?")] += 1
    out = {part: {e: counts[part][e] for e in LABELS} for part in counts}
    out["angles"] = dict(sorted(angles.items()))
    return out


def main():
    data = {"FER2013": fer2013(), "FER+": ferplus(), "RAF-DB": raf_db(), "KDEF": kdef()}
    for name, d in data.items():
        d["total"] = sum(d["train"].values()) + sum(d["test"].values())
    with open(OUT, "w") as f:
        json.dump(data, f, indent=2)
    for name, d in data.items():
        print(f"{name:8} total {d['total']:6}  train {sum(d['train'].values()):6}  test {sum(d['test'].values()):6}")


if __name__ == "__main__":
    main()
