# ============================================================
# SMART CLASSROOM - Upgrade Step C: offline experiment "SIMULATED REVIEWER" (not classroom data)
#
# Question: if the capture rule learns one confidence limit per critical emotion from Yes / No answers
# (core/calibration.py), do the captured moments become more often correct (precision), and how many
# true moments are lost (recall)?
#
# No lecturer answers exist yet, so a SIMULATED reviewer is used on the PUBLIC FER2013 test set:
#   my CNN v3 classifies every test face; a face predicted as a critical emotion with confidence >= 60%
#   is a "capture"; the simulated reviewer answers Yes if the true FER2013 label is that emotion, else No.
# The test set is split in two halves (same split every run):
#   half A = the answers the rule learns from,   half B = where precision / recall are measured.
# Also: the same with only 30 answers per emotion (more like a real class), repeated 50 times.
# Everything is numbers; no picture is saved. NEVER shown as classroom data.
#
#   python tools\evaluation\calibration_experiment.py           (about 2 minutes)
# Output: results\feedback_calibration.json, results\feedback_calibration.png
# ============================================================

import glob
import json
import os
import random
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from core import calibration
from models.classifier import EmotionClassifier

CRITICAL = ["sad", "angry", "fear", "disgust"]
OUTPUT = os.path.join("results", "feedback_calibration")
SMALL_ANSWERS, REPEATS = 30, 50


def classify_test_set(classifier):
    """(true label, predicted label, confidence) for every FER2013 test face (mirror averaging as live)."""
    faces, truth = [], []
    for emotion in classifier.labels:
        for path in sorted(glob.glob(os.path.join("dataset", "FER2013", "test", emotion, "*.jpg"))):
            faces.append(cv2.resize(cv2.imread(path, cv2.IMREAD_GRAYSCALE), (config.IMAGE_SIZE, config.IMAGE_SIZE)))
            truth.append(emotion)
    batch = (np.array(faces, "float32") / 255.0)[..., None]
    probabilities = []
    for start in range(0, len(batch), 256):
        part = batch[start:start + 256]
        both = classifier._run_model(np.concatenate([part, part[:, :, ::-1, :]])).numpy()
        probabilities.append((both[:len(part)] + both[len(part):]) / 2)
    probabilities = np.concatenate(probabilities)
    predicted = [classifier.labels[i] for i in probabilities.argmax(axis=1)]
    return truth, predicted, probabilities.max(axis=1).tolist()


def measure(rows, emotion, limit):
    """Precision / recall of 'capture emotion when confidence >= limit' on these rows."""
    captured = [t for t, p, c in rows if p == emotion and c >= limit - 1e-9]
    correct = sum(1 for t in captured if t == emotion)
    true_total = sum(1 for t, _, _ in rows if t == emotion)
    return {"captured": len(captured), "correct": correct,
            "precision": round(100 * correct / len(captured), 1) if captured else None,
            "recall": round(100 * correct / true_total, 1) if true_total else None}


def answers_for(rows, emotion, base):
    """The simulated reviewer's answers: (confidence, Yes = the true label is this emotion)."""
    return [(c, t == emotion) for t, p, c in rows if p == emotion and c >= base - 1e-9]


def main():
    print("Classifying the FER2013 test set with my CNN v3...")
    truth, predicted, confidence = classify_test_set(EmotionClassifier())
    rows = list(zip(truth, predicted, confidence))
    rng = random.Random(0)
    rng.shuffle(rows)
    half_a, half_b = rows[: len(rows) // 2], rows[len(rows) // 2:]
    report = {"label": "SIMULATED REVIEWER on the public FER2013 test set - not classroom data",
              "model": os.path.basename(config.MODEL_PATH), "faces": len(rows),
              "target_precision": config.CALIBRATION_TARGET_PRECISION, "scenarios": []}
    # The normal setting (60%) and the lowest setting the head of department may choose (40%)
    for base in (config.CAPTURE_MIN_CONFIDENCE, 0.40):
        scenario = {"normal_limit": base, "emotions": {}}
        print(f"\nNormal limit {round(100 * base)}%:")
        for emotion in CRITICAL:
            answers = answers_for(half_a, emotion, base)
            learned = calibration.choose_limit(answers, base)
            limit = learned["limit"] if learned else base
            small = []
            for _ in range(REPEATS):                    # a real class: only 30 answers to learn from
                sample = rng.sample(answers, min(SMALL_ANSWERS, len(answers)))
                chosen = calibration.choose_limit(sample, base)
                small.append(measure(half_b, emotion, chosen["limit"] if chosen else base) | {
                    "limit": chosen["limit"] if chosen else base})
            scenario["emotions"][emotion] = e = {
                "answers_half_a": len(answers), "learned_limit": limit,
                "reached_target": bool(learned and learned["reached"]),
                "before": measure(half_b, emotion, base), "after": measure(half_b, emotion, limit),
                "after_30_answers": {k: round(float(np.mean([s[k] for s in small if s[k] is not None])), 1)
                                     for k in ("limit", "precision", "recall")},
            }
            print(f"  {emotion:8} limit {base:.2f} -> {limit:.2f} | precision {e['before']['precision']}% -> "
                  f"{e['after']['precision']}% | recall {e['before']['recall']}% -> {e['after']['recall']}% "
                  f"| 30 answers: limit {e['after_30_answers']['limit']}, precision "
                  f"{e['after_30_answers']['precision']}%, recall {e['after_30_answers']['recall']}%")
        report["scenarios"].append(scenario)
    os.makedirs("results", exist_ok=True)
    with open(OUTPUT + ".json", "w") as f:
        json.dump(report, f, indent=2)
    draw_chart(report)
    print(f"Saved {OUTPUT}.json and {OUTPUT}.png")


def draw_chart(report):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(len(report["scenarios"]), 2, figsize=(10, 3.6 * len(report["scenarios"])), sharey=True)
    for row, scenario in zip(axes, report["scenarios"]):
        emotions = list(scenario["emotions"])
        x = np.arange(len(emotions))
        normal = round(100 * scenario["normal_limit"])
        for ax, measure_name in zip(row, ("precision", "recall")):
            before = [scenario["emotions"][e]["before"][measure_name] or 0 for e in emotions]
            after = [scenario["emotions"][e]["after"][measure_name] or 0 for e in emotions]
            ax.bar(x - 0.2, before, 0.4, label=f"normal limit {normal}%", color="#9DAACB")
            ax.bar(x + 0.2, after, 0.4, label="learned limit", color="#2952B3")
            for i, (b, a) in enumerate(zip(before, after)):
                ax.text(i - 0.2, b + 1, f"{b:.0f}", ha="center", fontsize=8)
                ax.text(i + 0.2, a + 1, f"{a:.0f}", ha="center", fontsize=8)
            ax.set_xticks(x, [e.capitalize() for e in emotions])
            ax.set_title(f"{measure_name.capitalize()} (%) - normal limit {normal}%", fontsize=10)
            ax.set_ylim(0, 105)
            if measure_name == "precision":
                ax.axhline(100 * report["target_precision"], color="#C2461A", linestyle="--", linewidth=1)
                ax.legend(loc="lower left", fontsize=8)
    fig.suptitle("Learning the limit from Yes/No answers - SIMULATED reviewer on FER2013 test (not classroom data)",
                 fontsize=10)
    fig.tight_layout()
    fig.savefig(OUTPUT + ".png", dpi=130)
    plt.close(fig)


if __name__ == "__main__":
    main()
