# ============================================================
# SMART CLASSROOM - Upgrade Step F: big-classroom robustness of MY CNN (v3) - no training
#
# In a big room the students at the back have SMALL faces, and the light is often dark or bright.
# Simulated on all 7,178 FER2013 test faces (public data, in memory only):
#   - face size: the 48 x 48 face is made smaller (48 / 36 / 28 / 20 / 14 px) and enlarged again to 48 x 48,
#     exactly what happens when the live system cuts a small face out of the camera picture
#   - light: brightness x 0.4 / 0.7 / 1.0 / 1.3 / 1.6 (the same levels as tools/models/model_report.py)
# For every size x light: accuracy and macro-F1 of my CNN (with mirror averaging, as live).
# "Still works" = macro-F1 at most 5 points below the full-size face in normal light.
# Face DETECTION of small faces is not simulated here: FER2013 crops are cut tightly around the face (no hair,
# forehead or neck), so YuNet's result on them would not show how it finds real small faces in a room.
# That is measured in the real room (table in results/robustness.md).
#
#   python tools\models\robustness_test.py          (about 3 minutes)
# Output: results\robustness.json, results\robustness.png
# ============================================================

import glob
import json
import os
import sys

import cv2
import numpy as np
from sklearn.metrics import f1_score

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from models.classifier import EmotionClassifier

SIZES = [48, 36, 28, 20, 14]            # 14 px is extra: to see where it breaks
LIGHTS = [0.4, 0.7, 1.0, 1.3, 1.6]
WORKS_WITHIN = 5.0                      # points of macro-F1 below the full-size, normal-light result
OUTPUT = os.path.join("results", "robustness")


def load_test_set(labels):
    faces, truth = [], []
    for index, emotion in enumerate(labels):
        for path in sorted(glob.glob(os.path.join("dataset", "FER2013", "test", emotion, "*.jpg"))):
            faces.append(cv2.imread(path, cv2.IMREAD_GRAYSCALE))
            truth.append(index)
    return np.array(faces), np.array(truth)


def change(face, size, light):
    """Light first (it belongs to the room), then the face seen at `size` pixels and enlarged to 48 again."""
    lit = np.clip(face.astype("float32") * light, 0, 255).astype("uint8")
    if size == config.IMAGE_SIZE:
        return lit
    small = cv2.resize(lit, (size, size), interpolation=cv2.INTER_AREA)
    return cv2.resize(small, (config.IMAGE_SIZE, config.IMAGE_SIZE))     # the classifier's own resize


def predict(classifier, faces):
    """My CNN with mirror averaging (normal + mirrored face), like the live system."""
    batch = (faces.astype("float32") / 255.0)[..., None]
    out = []
    for start in range(0, len(batch), 256):
        part = batch[start:start + 256]
        both = classifier._run_model(np.concatenate([part, part[:, :, ::-1, :]])).numpy()
        out.append((both[:len(part)] + both[len(part):]) / 2)
    return np.concatenate(out).argmax(axis=1)


def main():
    classifier = EmotionClassifier()
    faces, truth = load_test_set(classifier.labels)
    report = {"model": os.path.basename(config.MODEL_PATH), "test_faces": int(len(faces)), "sizes": SIZES,
              "lights": LIGHTS, "min_face_size_setting": config.MIN_FACE_SIZE, "results": []}
    for size in SIZES:
        for light in LIGHTS:
            predicted = predict(classifier, np.array([change(f, size, light) for f in faces]))
            row = {"size": size, "light": light,
                   "accuracy": round(100 * float(np.mean(predicted == truth)), 1),
                   "macro_f1": round(100 * f1_score(truth, predicted, average="macro"), 1)}
            report["results"].append(row)
            print(f"{size:2} px, light x{light}: accuracy {row['accuracy']}%, macro-F1 {row['macro_f1']}%")
    base = next(r for r in report["results"] if r["size"] == 48 and r["light"] == 1.0)
    working = [s for s in SIZES if next(r for r in report["results"] if r["size"] == s and r["light"] == 1.0)
               ["macro_f1"] >= base["macro_f1"] - WORKS_WITHIN]
    report["smallest_working_size"] = min(working)
    report["works_within_points"] = WORKS_WITHIN
    print(f"Smallest face that still works (macro-F1 within {WORKS_WITHIN} points, normal light): "
          f"{report['smallest_working_size']} px")
    with open(OUTPUT + ".json", "w") as f:
        json.dump(report, f, indent=2)
    draw(report)
    print(f"Saved {OUTPUT}.json and {OUTPUT}.png")


def draw(report):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8))
    names = {0.4: "very dark x0.4", 0.7: "dark x0.7", 1.0: "normal", 1.3: "bright x1.3", 1.6: "very bright x1.6"}
    for ax, key, title in zip(axes, ("accuracy", "macro_f1"), ("Accuracy of my CNN (%)", "Macro-F1 of my CNN (%)")):
        for light in report["lights"]:
            rows = [r for r in report["results"] if r["light"] == light]
            ax.plot([r["size"] for r in rows], [r[key] for r in rows], marker="o", label=names[light],
                    linewidth=2.2 if light == 1.0 else 1.2)
        ax.set_xlabel("Face size (pixels)")
        ax.set_title(title, fontsize=10)
        ax.invert_xaxis()                                   # big faces (front rows) on the left
        ax.axvline(report["smallest_working_size"], color="#C2461A", linestyle="--", linewidth=1)
        ax.grid(alpha=0.3)
    axes[0].legend(fontsize=7)
    fig.suptitle("Big-classroom robustness - FER2013 test faces made smaller / darker / brighter (simulated)", fontsize=10)
    fig.tight_layout()
    fig.savefig(OUTPUT + ".png", dpi=130)
    plt.close(fig)


if __name__ == "__main__":
    main()
