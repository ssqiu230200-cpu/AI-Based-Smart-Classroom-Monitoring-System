# ============================================================
# SMART CLASSROOM - Model upgrade Step 0: KDEF faces prepared like the live system
#
# KDEF (Karolinska Directed Emotional Faces; Lundqvist, Flykt & Öhman, 1998): 70 actors (35 women, 35 men),
# photographed twice (session A and B), 7 emotions, 5 head angles. Only the ORIGINAL KDEF photos are used
# (dataset\KDEF\); the averaged AKDEF faces are not extracted.
#
# File name, e.g. AF01ANS.JPG = session A | F(emale)/M(ale) | person 01-35 | emotion AN | angle S
#   emotions: AF fear, AN angry, DI disgust, HA happy, NE neutral, SA sad, SU surprise
#   angles:   S straight, HL/HR half left/right (~45 deg), FL/FR full profile (~90 deg)
# Every name is CHECKED against this pattern (and against its folder); broken / missing files are counted.
#
# Used: S, HL, HR. FL / FR (90 deg) are only counted - the live system shows no emotion beyond
# config.SIDE_FACE_YAW = 45 deg, so the model never needs them.
# Face: YuNet box + 5 points -> eyes level -> grayscale 48 x 48 (tools/datasets/raf_db_test.py live_face = the live crop).
# A photo where YuNet finds no face is LEFT OUT (the live system would not classify it either) and counted.
#
# Split by PERSON (woman 01 and man 01 are different people; sessions A and B are the SAME person):
#   20% of the 70 people -> test, ~10% -> validation, the rest -> train. Same number of women and men in each.
#   Fixed seed; the person IDs are saved in results\model_v4c\kdef_split.json so the split is repeatable.
#
# Privacy / licence: photos are read into memory only. The 48 x 48 arrays go to a TEMPORARY folder outside
# the project (deleted after training). No picture is copied into the project, shown or uploaded.
#
#   python tools\datasets\prepare_kdef.py          (about 3-5 minutes)
# Output: %TEMP%\sc_v4\kdef_data.npz, results\model_v4c\kdef_split.json, results\model_v4c\kdef_counts.md
# ============================================================

import hashlib
import json
import os
import re
import sys
from collections import Counter

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from tools.datasets.prepare_ferplus import TEMP
from tools.datasets.raf_db_test import LABELS, live_face

KDEF_DIR = os.path.join(config.BASE_DIR, "dataset", "KDEF")
KDEF_DATA = os.path.join(TEMP, "kdef_data.npz")
OUT = os.path.join(config.BASE_DIR, "results", "model_v4c")
SPLIT_FILE = os.path.join(OUT, "kdef_split.json")

KDEF_TO_MINE = {"AN": "angry", "DI": "disgust", "AF": "fear", "HA": "happy", "NE": "neutral", "SA": "sad", "SU": "surprise"}
USED_ANGLES = ["S", "HL", "HR"]
ALL_ANGLES = ["S", "HL", "HR", "FL", "FR"]
NAME = re.compile(r"^([AB])([FM])(\d\d)(AF|AN|DI|HA|NE|SA|SU)(S|HL|HR|FL|FR)\.JPG$", re.IGNORECASE)
TEST_PER_GENDER, VAL_PER_GENDER = 7, 3          # 14 of 70 people = 20% test, 6 = ~9% validation, 50 train
SEED = 0


def read_names():
    """All photo files -> (good rows, problems). A row: path, session, person, emotion code, angle code."""
    rows, problems = [], []
    for folder in sorted(os.listdir(KDEF_DIR)):
        for name in sorted(os.listdir(os.path.join(KDEF_DIR, folder))):
            match = NAME.match(name)
            if not match:
                problems.append(f"{folder}/{name}: name does not match the KDEF pattern")
                continue
            session, gender, number, emotion, angle = (g.upper() for g in match.groups())
            if folder.upper() != session + gender + number:
                problems.append(f"{folder}/{name}: file is in the wrong folder")
                continue
            rows.append((os.path.join(KDEF_DIR, folder, name), session, gender + number, emotion, angle))
    return rows, problems


def missing_photos(rows):
    """Every session x person x emotion x angle should exist once."""
    have = Counter((s, p, e, a) for _, s, p, e, a in rows)
    people = sorted({p for _, _, p, _, _ in rows})
    missing = [f"{s}{p}{e}{a}" for s in "AB" for p in people for e in KDEF_TO_MINE for a in ALL_ANGLES
               if have[(s, p, e, a)] == 0]
    doubles = [k for k, n in have.items() if n > 1]
    return missing, doubles


def person_split(people):
    """Same number of women and men in test / validation (fixed seed)."""
    rng = np.random.default_rng(SEED)
    split = {}
    for gender in "FM":
        group = sorted(p for p in people if p.startswith(gender))
        order = list(rng.permutation(group))
        for p in order[:TEST_PER_GENDER]:
            split[p] = "test"
        for p in order[TEST_PER_GENDER:TEST_PER_GENDER + VAL_PER_GENDER]:
            split[p] = "val"
        for p in order[TEST_PER_GENDER + VAL_PER_GENDER:]:
            split[p] = "train"
    return split


def main():
    rows, problems = read_names()
    missing, doubles = missing_photos(rows)
    people = sorted({p for _, _, p, _, _ in rows})
    split = person_split(people)

    detector = cv2.FaceDetectorYN_create(config.YUNET_PATH, "", (200, 200), score_threshold=config.YUNET_SCORE_THRESHOLD)
    faces, labels, angles, persons, sessions, yaws = [], [], [], [], [], []
    broken, not_found, seen_hashes, same_photo = [], [], {}, []
    profile_count = Counter()
    for path, session, person, emotion, angle in rows:
        short = os.path.basename(path)
        with open(path, "rb") as f:
            data = f.read()
        digest = hashlib.md5(data).hexdigest()                 # identical photo saved under two names?
        if digest in seen_hashes:                              # known KDEF fault: a copy of another photo
            same_photo.append(f"{short} = {seen_hashes[digest]}")   # under a wrong name -> left out
            continue
        seen_hashes[digest] = short
        picture = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)   # memory only
        if picture is None or picture.shape[0] < 100 or picture.shape[1] < 100:
            broken.append(short)
            continue
        if angle not in USED_ANGLES:
            profile_count[(KDEF_TO_MINE[emotion], angle)] += 1     # 90 deg: counted only
            continue
        face, yaw, found = live_face(detector, picture)
        if not found:
            not_found.append(short)
            continue
        faces.append(face)
        labels.append(LABELS.index(KDEF_TO_MINE[emotion]))
        angles.append(angle)
        persons.append(person)
        sessions.append(session)
        yaws.append(np.nan if yaw is None else yaw)

    labels, angles, persons = np.array(labels), np.array(angles), np.array(persons)
    parts = np.array([split[p] for p in persons])
    os.makedirs(TEMP, exist_ok=True)
    np.savez_compressed(KDEF_DATA, x=np.array(faces, np.uint8), label=labels, angle=angles, person=persons,
                        session=np.array(sessions), yaw=np.array(yaws, np.float32), part=parts)

    os.makedirs(OUT, exist_ok=True)
    with open(SPLIT_FILE, "w") as f:
        json.dump({"seed": SEED, "note": "KDEF person IDs only (F = woman, M = man; sessions A and B = same person)",
                   **{part: sorted(p for p, s in split.items() if s == part) for part in ("train", "val", "test")}},
                  f, indent=2)

    # ---- report (numbers only) ----
    mapping = Counter(e for _, _, _, e, _ in rows)
    lines = ["# KDEF prepared like the live system (Step 0)", "",
             "Made by `tools/datasets/prepare_kdef.py`. Only numbers - no KDEF photo is copied, shown or uploaded.", "",
             f"- Photo files found: **{len(rows) + len(problems)}** in {len(os.listdir(KDEF_DIR))} folders; "
             f"names that do not fit the pattern / wrong folder: **{len(problems)}**",
             f"- People: **{len(people)}** ({sum(p.startswith('F') for p in people)} women, "
             f"{sum(p.startswith('M') for p in people)} men), sessions A and B",
             f"- Missing photos (expected 2 sessions x {len(people)} people x 7 emotions x 5 angles): **{len(missing)}**"
             + (f" ({', '.join(missing)})" if missing else ""),
             f"- Same name twice: **{len(doubles)}**; copy of another photo under a wrong name (left out): "
             f"**{len(same_photo)}**"
             + (f" ({'; '.join(same_photo)})" if same_photo else ""),
             f"- Broken / unreadable files: **{len(broken)}**" + (f" ({', '.join(broken)})" if broken else ""),
             f"- Used angles S / HL / HR: YuNet found no face in **{len(not_found)}** photos (left out)"
             + (f": {', '.join(not_found)}" if not_found else ""),
             f"- Full profiles FL / FR (90 deg, not used): **{sum(profile_count.values())}** photos counted", "",
             "## Emotion code -> my label", "", "| KDEF code | My label | Index in labels.json | Photos (all angles) |",
             "|---|---|---|---|"]
    lines += [f"| {code} | {mine} | {LABELS.index(mine)} | {mapping[code]} |"
              for code, mine in sorted(KDEF_TO_MINE.items(), key=lambda kv: LABELS.index(kv[1]))]
    lines += ["", "## Faces used: emotion x angle x split", "",
              "| Emotion | " + " | ".join(f"{part} {a}" for part in ("train", "val", "test") for a in USED_ANGLES) + " | Total |",
              "|---|" + "---|" * 10]
    for i, emotion in enumerate(LABELS):
        cells = [int(((labels == i) & (angles == a) & (parts == part)).sum()) for part in ("train", "val", "test")
                 for a in USED_ANGLES]
        lines.append(f"| {emotion} | " + " | ".join(map(str, cells)) + f" | {sum(cells)} |")
    totals = [int(((angles == a) & (parts == part)).sum()) for part in ("train", "val", "test") for a in USED_ANGLES]
    lines.append("| **all** | " + " | ".join(map(str, totals)) + f" | {sum(totals)} |")
    lines += ["", "People per split: " + ", ".join(f"{part} {sum(1 for s in split.values() if s == part)}"
                                                    for part in ("train", "val", "test"))
              + " (no person in two splits). Person IDs: `results/model_v4c/kdef_split.json`.", ""]
    with open(os.path.join(OUT, "kdef_counts.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print("\n".join(lines))
    if problems:
        print("Name problems:", *problems, sep="\n  ")


if __name__ == "__main__":
    main()
