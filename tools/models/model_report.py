# ============================================================
# SMART CLASSROOM - Chapter 4: model evaluation
# Compares all trained models on the SAME 7,178 FER2013 test images:
#   accuracy, macro F1, precision / recall / F1 per emotion,
#   with and without mirror averaging, prediction speed,
#   and how accuracy + face detection change in darker / brighter light.
# Images are only read into memory; nothing is written except the results file.
#
# Run from the project folder (best when nothing else is using the CPU):
#   python tools\models\model_report.py
# Output: results\model_report.json  (used by tools\evaluation\chapter4_report.py)
# ============================================================

import glob
import json
import os
import random
import sys
import time

import cv2
import numpy as np
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_recall_fscore_support

# Lets this script find config.py and core/ in the project folder
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from models.detector import FaceDetector
from tensorflow.keras.models import load_model

MODELS = [
    ("Baseline CNN", "emotion_model_baseline.keras"),
    ("CNN best (train_model.py)", "emotion_model_best.keras"),
    ("CNN V2 (train_model_v2.py)", "emotion_model_v2_best.keras"),
    ("CNN V3 (train_model_v3.py)", "emotion_model_v3_best.keras"),
]
LIGHT_LEVELS = [0.4, 0.7, 1.0, 1.3, 1.6]       # 1.0 = original, lower = darker, higher = brighter
OUTPUT = os.path.join("results", "model_report.json")

with open(config.LABELS_PATH) as f:
    LABELS = json.load(f)["labels"]


def load_folder(folder):
    """All images of dataset/<folder>, as 48x48 grayscale arrays scaled 0-1, plus their labels."""
    images, labels = [], []
    for index, label in enumerate(LABELS):
        for path in sorted(glob.glob(os.path.join("dataset", "FER2013", folder, label, "*.jpg"))):
            images.append(cv2.imread(path, cv2.IMREAD_GRAYSCALE))
            labels.append(index)
    return np.array(images, "float32")[..., None] / 255.0, np.array(labels)


def dataset_counts():
    counts = {}
    for folder in ["train", "test"]:
        counts[folder] = {label: len(glob.glob(os.path.join("dataset", "FER2013", folder, label, "*.jpg"))) for label in LABELS}
    return counts


def metrics(true, probabilities):
    predicted = np.argmax(probabilities, axis=1)
    precision, recall, f1, support = precision_recall_fscore_support(true, predicted, labels=range(len(LABELS)),
                                                                     zero_division=0)
    return {
        "accuracy": round(float(accuracy_score(true, predicted)), 4),
        "macro_f1": round(float(f1_score(true, predicted, average="macro")), 4),
        "weighted_f1": round(float(f1_score(true, predicted, average="weighted")), 4),
        "per_class": {label: {"precision": round(float(p), 2), "recall": round(float(r), 2),
                              "f1": round(float(f), 2), "support": int(s)}
                      for label, p, r, f, s in zip(LABELS, precision, recall, f1, support)},
        "confusion_matrix": confusion_matrix(true, predicted, labels=range(len(LABELS))).tolist(),
    }


def change_light(images, factor):
    """Darker (< 1) or brighter (> 1) version of the images, kept between 0 and 1."""
    return np.clip(images * factor, 0, 1)


def face_canvases(images, factor, count=300, seed=0):
    """Test faces enlarged and placed on a grey background, like a face in a camera picture."""
    random.seed(seed)
    picks = random.sample(range(len(images)), count)
    canvases = []
    for i in picks:
        face = (change_light(images[i], factor)[..., 0] * 255).astype("uint8")
        face = cv2.resize(face, (192, 192))
        canvas = cv2.copyMakeBorder(face, 64, 64, 64, 64, cv2.BORDER_CONSTANT, value=int(128 * factor))
        canvases.append(cv2.cvtColor(canvas, cv2.COLOR_GRAY2BGR))
    return canvases


def main():
    print("Loading the test images...")
    test_images, test_labels = load_folder("test")
    report = {"dataset": dataset_counts(), "test_images": int(len(test_labels)), "models": [], "lighting": {}}

    for name, path in MODELS:
        path = os.path.join("models", path)          # v1.3.0: trained models are in models
        if not os.path.exists(path):
            print(f"- {name}: {path} not found, skipped")
            continue
        print(f"- {name}...")
        model = load_model(path, compile=False)
        model.predict(test_images[:64], verbose=0)                      # warm-up
        start = time.perf_counter()
        normal = model.predict(test_images, batch_size=256, verbose=0)
        ms_per_image = (time.perf_counter() - start) / len(test_images) * 1000
        mirrored = model.predict(test_images[:, :, ::-1, :], batch_size=256, verbose=0)
        report["models"].append({
            "name": name,
            "file": path,
            "parameters": int(model.count_params()),
            "ms_per_image_batch": round(ms_per_image, 2),
            "normal": metrics(test_labels, normal),
            "mirror": metrics(test_labels, (normal + mirrored) / 2),
        })

    # Lighting test with the model the live system uses
    final_name = next((m["name"] for m in report["models"] if m["file"] == os.path.basename(config.MODEL_PATH)), None)
    print(f"Lighting test with the live model ({final_name})...")
    model = load_model(config.MODEL_PATH, compile=False)
    detectors = {"YuNet": FaceDetector("yunet"), "Haar": FaceDetector("haar")}
    for factor in LIGHT_LEVELS:
        images = change_light(test_images, factor)
        probabilities = model.predict(images, batch_size=256, verbose=0)
        if config.MIRROR_AVERAGING:
            probabilities = (probabilities + model.predict(images[:, :, ::-1, :], batch_size=256, verbose=0)) / 2
        canvases = face_canvases(test_images, factor)
        detection = {name: round(100 * sum(len(d.detect(c)) > 0 for c in canvases) / len(canvases), 1)
                     for name, d in detectors.items()}
        report["lighting"][str(factor)] = {
            "accuracy": round(float(accuracy_score(test_labels, np.argmax(probabilities, axis=1))), 4),
            "detection_rate": detection,
        }
        print(f"  light x{factor}: accuracy {report['lighting'][str(factor)]['accuracy']:.4f}, detection {detection}")
    report["live_model"] = final_name
    report["mirror_averaging"] = config.MIRROR_AVERAGING

    os.makedirs("results", exist_ok=True)
    with open(OUTPUT, "w") as f:
        json.dump(report, f, indent=2)
    print(f"\nSaved {OUTPUT}")
    for m in report["models"]:
        print(f"  {m['name']:<28} accuracy {m['normal']['accuracy']:.4f} / with mirror {m['mirror']['accuracy']:.4f}")


if __name__ == "__main__":
    main()
