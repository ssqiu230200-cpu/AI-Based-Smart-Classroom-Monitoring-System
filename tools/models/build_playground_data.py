# ============================================================
# SMART CLASSROOM - data for the Model Playground (AI Model page, Stage B)
#
# Takes the FER2013 TEST pictures (PublicTest + PrivateTest rows of dataset/FER2013/fer2013.csv) together with the
# FER+ votes of the same rows (dataset/FERPlus/fer2013new.csv - same row order, 10 annotators per picture) and keeps
# only pictures whose FER+ MAJORITY vote is one of the 7 model classes, with NO tie for first place
# (contempt / unknown / not-a-face majorities and tied votes are left out).
#
# Output (local only - dataset/ is never committed or published):
#   dataset/FERPlus/playground_test.npz   faces (48x48 grey), FER+ votes (7 classes + other), FER+ label,
#                                         original FER2013 label, fer2013.csv row number, exact-training-copy flag
#   results/playground_counts.json        how many pictures remain per class (numbers only)
#
#   python tools\models\build_playground_data.py
# ============================================================

import csv
import json
import os
import sys

import numpy as np

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT)

MY_LABELS = ["angry", "disgust", "fear", "happy", "neutral", "sad", "surprise"]          # models/labels.json order
CSV_LABELS = ["angry", "disgust", "fear", "happy", "sad", "surprise", "neutral"]         # fer2013.csv numbers 0-6
FERPLUS_COLUMNS = {"anger": "angry", "disgust": "disgust", "fear": "fear", "happiness": "happy",
                   "neutral": "neutral", "sadness": "sad", "surprise": "surprise"}
FER_CSV = os.path.join(PROJECT, "dataset", "FER2013", "fer2013.csv")
PLUS_CSV = os.path.join(PROJECT, "dataset", "FERPlus", "fer2013new.csv")
OUT = os.path.join(PROJECT, "dataset", "FERPlus", "playground_test.npz")
COUNTS = os.path.join(PROJECT, "results", "playground_counts.json")
DUPS = os.path.join(PROJECT, "results", "overlap", "fer_dups.json")


def main():
    with open(FER_CSV) as f:
        fer = list(csv.DictReader(f))
    with open(PLUS_CSV) as f:
        plus = list(csv.DictReader(f))
    if len(fer) != len(plus):
        raise SystemExit(f"fer2013.csv has {len(fer)} rows, fer2013new.csv {len(plus)}: not the same file version")
    exact = set()
    if os.path.exists(DUPS):
        with open(DUPS) as f:
            exact = set(json.load(f).get("dup_test_rows_usable", []))
    keep, why = [], {"not_test": 0, "majority_other": 0, "tie": 0, "no_votes": 0}
    for row, (a, b) in enumerate(zip(fer, plus)):
        if a["Usage"] == "Training":
            why["not_test"] += 1
            continue
        votes = [int(float(b[column])) for column in FERPLUS_COLUMNS]          # in MY_LABELS order
        other = int(float(b["contempt"])) + int(float(b["unknown"])) + int(float(b["NF"]))
        best = max(votes)
        if best == 0 and other == 0:
            why["no_votes"] += 1                                                # nobody labelled this picture
            continue
        if best <= max(int(float(b["contempt"])), int(float(b["unknown"])), int(float(b["NF"]))):
            why["majority_other"] += 1                                          # contempt / unknown / not a face
            continue
        if votes.count(best) > 1:
            why["tie"] += 1                                                     # two classes share first place
            continue
        keep.append((row, votes, other, MY_LABELS[votes.index(best)], CSV_LABELS[int(a["emotion"])], a["pixels"]))
    faces = np.array([np.array(p.split(), np.uint8).reshape(48, 48) for *_, p in keep])
    np.savez_compressed(
        OUT, faces=faces, votes=np.array([v for _, v, *_ in keep], np.uint8),
        other_votes=np.array([o for _, _, o, *_ in keep], np.uint8),
        ferplus=np.array([MY_LABELS.index(k[3]) for k in keep], np.uint8),
        fer2013=np.array([MY_LABELS.index(k[4]) for k in keep], np.uint8),
        row=np.array([k[0] for k in keep], np.int32),
        exact_copy=np.array([k[0] in exact for k in keep], bool))
    per_class = {e: sum(1 for k in keep if k[3] == e) for e in MY_LABELS}
    counts = {"source": "FER2013 PublicTest + PrivateTest rows of fer2013.csv with the FER+ votes of fer2013new.csv",
              "rule": "FER+ majority vote is one of the 7 model classes and has no tie for first place",
              "test_pictures": sum(1 for r in fer if r["Usage"] != "Training"), "kept": len(keep),
              "left_out": {k: v for k, v in why.items() if k != "not_test"}, "per_class": per_class,
              "exact_training_copies_among_kept": int(sum(1 for k in keep if k[0] in exact)),
              "original_split": True}
    with open(COUNTS, "w", encoding="utf-8") as f:
        json.dump(counts, f, indent=1)
    print(json.dumps(counts, indent=1))


if __name__ == "__main__":
    main()
