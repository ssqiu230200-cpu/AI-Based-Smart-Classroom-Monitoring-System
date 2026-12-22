# ============================================================
# SMART CLASSROOM - Side faces: the LIVE model on KDEF full-profile photos (FL / FR, ~90 deg)
#
# Exactly the live path: YuNet face + 5 points (models/detector.py) -> head turn from the points
# (core/head_pose.py) -> the live classifier (models/classifier.py, config.LIVE_MODEL_SET).
# Only the 14 KDEF TEST people (results/model_v4c/kdef_split.json), never used for training.
# Also measures the head turn YuNet gives for straight (S) and 45 deg (HL/HR) photos, to check the
# "emotion shown below 45 deg" rule. Photos are read into memory only; nothing is saved but numbers.
#
#   python tools\datasets\kdef_profile_test.py          (about 3 minutes)
# Output: results\side_faces\kdef_profile.json
# ============================================================

import json
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config                                                       # noqa: E402
from core import head_pose                                         # noqa: E402
from models.classifier import EmotionClassifier                      # noqa: E402
from models.detector import FaceDetector                              # noqa: E402
from core.engagement import EMOTIONS                               # noqa: E402
from tools.datasets.prepare_kdef import KDEF_TO_MINE, NAME, SPLIT_FILE, read_names   # noqa: E402

OUT = os.path.join(config.BASE_DIR, "results", "side_faces", "kdef_profile.json")
GROUPS = {"straight": ("S",), "45 deg": ("HL", "HR"), "profile 90 deg": ("FL", "FR")}


def macro_f1(truth, predicted):
    f1s = []
    for e in EMOTIONS:
        tp = sum(1 for t, p in zip(truth, predicted) if t == e and p == e)
        fp = sum(1 for t, p in zip(truth, predicted) if t != e and p == e)
        fn = sum(1 for t, p in zip(truth, predicted) if t == e and p != e)
        f1s.append(2 * tp / (2 * tp + fp + fn) if tp else 0.0)
    return 100 * sum(f1s) / len(f1s)


def main():
    test_people = set(json.load(open(SPLIT_FILE))["test"])
    detector, classifier = FaceDetector(), EmotionClassifier()
    results = {g: {"truth": [], "predicted": [], "yaw": [], "not_found": 0} for g in GROUPS}
    for path in read_names_paths():
        match = NAME.match(os.path.basename(path))
        person = match.group(2) + match.group(3)
        angle = match.group(5).upper()
        if person not in test_people:
            continue
        group = next(g for g, angles in GROUPS.items() if angle in angles)
        picture = cv2.imread(path)
        if picture is None:
            continue
        faces = detector.detect(picture)
        if len(faces) == 0:
            results[group]["not_found"] += 1          # the live system would not see this face either
            continue
        biggest = max(range(len(faces)), key=lambda i: faces[i][2] * faces[i][3])
        points = (detector.last_landmarks or [None] * len(faces))[biggest]
        angles = head_pose.head_angles(points)
        yaw = angles[0] if angles else None
        probs = classifier.predict(picture, [faces[biggest]], [points] if config.FACE_ALIGNMENT else None, [yaw])[0]
        results[group]["truth"].append(KDEF_TO_MINE[match.group(4).upper()])
        results[group]["predicted"].append(EMOTIONS[int(np.argmax(probs))])
        if yaw is not None:
            results[group]["yaw"].append(abs(yaw))

    summary = {"live_model_set": config.LIVE_MODEL_SET, "test_people": len(test_people), "groups": {}}
    for group, r in results.items():
        n = len(r["truth"])
        yaw = np.array(r["yaw"]) if r["yaw"] else np.array([np.nan])
        summary["groups"][group] = {
            "faces_classified": n, "not_found_by_yunet": r["not_found"],
            "accuracy": round(100 * sum(t == p for t, p in zip(r["truth"], r["predicted"])) / n, 1) if n else None,
            "macro_f1": round(macro_f1(r["truth"], r["predicted"]), 1) if n else None,
            "measured_yaw_median": round(float(np.nanmedian(yaw)), 1),
            "measured_yaw_over_45": int(np.sum(yaw > config.SIDE_FACE_YAW)),
            "predicted_counts": {e: r["predicted"].count(e) for e in EMOTIONS}}
        g = summary["groups"][group]
        print(f"{group}: {n} faces (+{r['not_found']} not found) | acc {g['accuracy']}% | macro-F1 {g['macro_f1']}% | "
              f"yaw median {g['measured_yaw_median']} deg, over 45: {g['measured_yaw_over_45']}", flush=True)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=1)


def read_names_paths():
    """All KDEF photo paths whose name passes the check (tools/prepare_kdef.read_names)."""
    rows, _ = read_names()
    return [row[0] for row in rows]


if __name__ == "__main__":
    main()
