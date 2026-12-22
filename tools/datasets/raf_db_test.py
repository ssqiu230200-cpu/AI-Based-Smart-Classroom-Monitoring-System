# ============================================================
# SMART CLASSROOM - RAF-DB Part 1: cross-dataset test (no training)
#
# My CNNs were trained on FER2013 only. RAF-DB (Li, Deng & Du, CVPR 2017; Li & Deng, IEEE TIP 2019) is a
# DIFFERENT data set of real-world faces, so it shows how well the models work on faces they have never seen.
# Official split: only the 3,068 "test_" pictures are used here.
#
# Each face is prepared exactly like in the live system (models/detector.py + models/classifier.py):
#   aligned RAF-DB picture -> border added (YuNet needs some room around the face) -> YuNet box + 5 face points
#   -> eyes turned level (align_face) -> grayscale 48 x 48 -> 0-1
#   (if YuNet finds no face, the whole aligned picture is used - counted in the report)
# Small faces: the 48 x 48 face made 36 / 28 / 20 px and enlarged again (like a far face cut from the camera).
# Models (mirror averaging on, as live): v3, v4, v4b alone, and v3 + v4b = the live mix
#   (each model's temperature, v3 weight by the head turn measured from the face points).
#
# Licence: RAF-DB is for academic, non-commercial use. Pictures are read into memory only - no picture,
# crop or label file is copied, saved or shown. Only numbers go into the results.
#
#   python tools\datasets\raf_db_test.py          (about 5 minutes)
# Output: results\raf_db\part1_cross_dataset.json, results\raf_db\confusion_v3_v4b.png (numbers only), results\raf_db.md
# ============================================================

import json
import os
import sys

import cv2
import numpy as np
from sklearn.metrics import confusion_matrix, f1_score
from tensorflow.keras.models import load_model

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from models.classifier import EmotionClassifier, align_face, compiled, temper, v3_weight
from core.head_pose import head_angles

RAF_DIR = os.path.join(config.BASE_DIR, "dataset", "RAF-DB")
OUT = os.path.join(config.BASE_DIR, "results", "raf_db")
SIZES = [48, 36, 28, 20]
LABELS = ["angry", "disgust", "fear", "happy", "neutral", "sad", "surprise"]     # my model's order (labels.json)
# RAF-DB numbers -> my emotion names (RAF: 1 Surprise, 2 Fear, 3 Disgust, 4 Happiness, 5 Sadness, 6 Anger, 7 Neutral)
RAF_TO_MINE = {1: "surprise", 2: "fear", 3: "disgust", 4: "happy", 5: "sad", 6: "angry", 7: "neutral"}
MODELS = ["v3", "v4", "v4b", "v3+v4b"]
PAD = 50                                         # border around the 100 x 100 picture so YuNet sees a whole face


def read_labels(split):
    """[(file name of the aligned picture, my class index)] for 'train' or 'test', in file order."""
    rows = []
    with open(os.path.join(RAF_DIR, "EmoLabel", "list_patition_label.txt")) as f:
        for line in f:
            if line.strip():
                name, number = line.split()
                if name.startswith(split + "_"):
                    rows.append((name.replace(".jpg", "_aligned.jpg"), LABELS.index(RAF_TO_MINE[int(number)])))
    return rows


def live_face(detector, picture):
    """One RAF-DB picture -> (48 x 48 face like the live system, yaw in degrees or None, found by YuNet?)."""
    frame = cv2.copyMakeBorder(picture, PAD, PAD, PAD, PAD, cv2.BORDER_REPLICATE)
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    detector.setInputSize((frame.shape[1], frame.shape[0]))
    _, found = detector.detect(frame)
    if found is None or len(found) == 0:
        face = cv2.cvtColor(picture, cv2.COLOR_BGR2GRAY)            # not found: the whole aligned picture
        return cv2.resize(face, (48, 48)), None, False
    d = max(found, key=lambda row: row[14])                          # the most certain face
    x, y = max(0, int(d[0])), max(0, int(d[1]))
    w, h = min(int(d[2]), frame.shape[1] - x), min(int(d[3]), frame.shape[0] - y)
    points = [(float(d[i]), float(d[i + 1])) for i in range(4, 14, 2)]
    face = align_face(gray, (x, y, w, h), points)
    angles = head_angles(points)
    return cv2.resize(face, (48, 48)), (angles[0] if angles else None), True


def plain_face(picture):
    """The whole aligned picture, only made grayscale 48 x 48 (for comparison)."""
    return cv2.resize(cv2.cvtColor(picture, cv2.COLOR_BGR2GRAY), (48, 48))


def seen_at(faces, size):
    if size == 48:
        return faces
    return np.array([cv2.resize(cv2.resize(f, (size, size), interpolation=cv2.INTER_AREA), (48, 48)) for f in faces])


def probabilities(run, faces):
    batch = (faces.astype(np.float32) / 255.0)[..., None]
    return np.concatenate([EmotionClassifier.run(run, batch[i:i + 512], True) for i in range(0, len(batch), 512)])


def all_models(runs, faces, yaws):
    """Each model's 7 probabilities per face; v3 + v4b mixed like models/classifier.py (temperatures + head turn)."""
    p = {name: probabilities(run, faces) for name, run in runs.items()}
    weights = np.array([v3_weight(yaw) for yaw in yaws])[:, None]
    p3 = temper(p["v3"], config.TEMPERATURES["v3"] if config.TEMPERATURE_SCALING else 1.0)
    p4b = temper(p["v4b"], config.TEMPERATURES["v4b"] if config.TEMPERATURE_SCALING else 1.0)
    p["v3+v4b"] = weights * p3 + (1 - weights) * p4b
    return p


def scores(prob, truth, details=False):
    predicted = prob.argmax(axis=1)
    result = {"accuracy": round(100 * float(np.mean(predicted == truth)), 1),
              "macro_f1": round(100 * f1_score(truth, predicted, average="macro", labels=range(7)), 1)}
    if details:
        per = f1_score(truth, predicted, average=None, labels=range(7))
        result["per_emotion_f1"] = {LABELS[i]: round(100 * float(v), 1) for i, v in enumerate(per)}
        result["confusion"] = confusion_matrix(truth, predicted, labels=range(7)).tolist()
    return result


def fer_reference():
    """The same models on FER2013 test faces (straight, original labels) from Part 2, for the 'drop' column."""
    path = os.path.join(config.BASE_DIR, "results", "model_v4b", "size_pose_comparison.json")
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        rows = json.load(f)["rows"]
    names = {"v3": "v3", "v4": "v4", "v4b": "v4b", "v3+v4b": "ensemble_pose_b"}
    return {str(r["size"]): {m: r[names[m]]["original"] for m in MODELS} for r in rows if r["angle"] == 0 and r["size"] in SIZES}


def main():
    rows = read_labels("test")
    truth = np.array([label for _, label in rows])
    detector = cv2.FaceDetectorYN_create(config.YUNET_PATH, "", (200, 200), score_threshold=config.YUNET_SCORE_THRESHOLD)
    live, plain, yaws, found = [], [], [], 0
    for name, _ in rows:
        picture = cv2.imread(os.path.join(RAF_DIR, "aligned", name))       # memory only
        face, yaw, ok = live_face(detector, picture)
        live.append(face), plain.append(plain_face(picture)), yaws.append(yaw)
        found += ok
    live, plain = np.array(live), np.array(plain)
    print(f"{len(rows)} test faces, YuNet found {found} ({100 * found / len(rows):.1f}%)", flush=True)

    runs = {name: compiled(load_model(os.path.join(config.MODELS_DIR, config.MODEL_FILES[name]), compile=False))
            for name in ("v3", "v4", "v4b")}
    report = {"test_faces": len(rows), "yunet_found": found,
              "turned_over_45": int(sum(1 for y in yaws if y is not None and abs(y) > config.SIDE_FACE_YAW)),
              "class_counts": {LABELS[i]: int((truth == i).sum()) for i in range(7)},
              "mapping": {str(k): v for k, v in RAF_TO_MINE.items()}, "sizes": {}, "fer2013_reference": fer_reference()}
    for size in SIZES:
        p = all_models(runs, seen_at(live, size), yaws)
        report["sizes"][str(size)] = {m: scores(p[m], truth, details=True) for m in MODELS}
        print(f"{size} px | " + " | ".join(f"{m} acc {report['sizes'][str(size)][m]['accuracy']} "
                                          f"F1 {report['sizes'][str(size)][m]['macro_f1']}" for m in MODELS), flush=True)
    p = all_models(runs, plain, [None] * len(plain))
    report["plain_crop_48"] = {m: scores(p[m], truth) for m in MODELS}

    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "part1_cross_dataset.json"), "w") as f:
        json.dump(report, f, indent=2)
    save_confusion_png(report["sizes"]["48"]["v3+v4b"]["confusion"])
    write_markdown(report)
    print("Saved results\\raf_db.md and results\\raf_db\\")


def save_confusion_png(matrix):
    """Confusion matrix of v3 + v4b at 48 px as a chart of NUMBERS (no face pictures)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    matrix = np.array(matrix)
    share = matrix / matrix.sum(axis=1, keepdims=True)
    fig, ax = plt.subplots(figsize=(7, 6))
    ax.imshow(share, cmap="Blues", vmin=0, vmax=1)
    for i in range(7):
        for j in range(7):
            ax.text(j, i, f"{matrix[i, j]}\n{100 * share[i, j]:.0f}%", ha="center", va="center", fontsize=8,
                    color="white" if share[i, j] > 0.5 else "black")
    ax.set_xticks(range(7), LABELS, rotation=45)
    ax.set_yticks(range(7), LABELS)
    ax.set_xlabel("Predicted"), ax.set_ylabel("True (RAF-DB label)")
    ax.set_title("v3 + v4b on RAF-DB test (3,068 faces, 48 px)")
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "confusion_v3_v4b.png"), dpi=120)
    plt.close(fig)


def write_markdown(report):
    sizes, ref = report["sizes"], report["fer2013_reference"]
    lines = ["# RAF-DB results", "",
             "RAF-DB (Real-world Affective Faces, basic emotion set) is used with official academic access from the "
             "authors, for non-commercial research only. No RAF-DB picture or label file is copied into the project "
             "results, reports or slides – only numbers. "
             "References: S. Li, W. Deng and J. Du, \"Reliable Crowdsourcing and Deep Locality-Preserving Learning for "
             "Expression Recognition in the Wild\", CVPR 2017; S. Li and W. Deng, \"Reliable Crowdsourcing and Deep "
             "Locality-Preserving Learning for Unconstrained Facial Expression Recognition\", IEEE TIP 28(1), 2019.", "",
             "## Label mapping (RAF-DB number → my class)", "",
             "| RAF-DB | " + " | ".join(report["mapping"]) + " |", "|---|" + "---|" * 7,
             "| My class | " + " | ".join(report["mapping"].values()) + " |", "",
             "## Part 1 – Cross-dataset test (no training)", "",
             f"Made by `tools/datasets/raf_db_test.py`. Official RAF-DB test set: {report['test_faces']:,} faces "
             f"(" + ", ".join(f"{k} {v}" for k, v in report["class_counts"].items()) + "). "
             "Each face is prepared like the live system: YuNet face box and 5 points, eyes turned level, grayscale "
             f"48 × 48, mirror averaging; v3 + v4b mixed with each model's temperature and the v3 weight from the head "
             f"turn. YuNet found the face in {report['yunet_found']:,} of {report['test_faces']:,} pictures "
             f"({100 * report['yunet_found'] / report['test_faces']:.1f}%; otherwise the whole aligned picture was used). "
             f"{report['turned_over_45']} faces are turned more than {config.SIDE_FACE_YAW}° (the live system would give "
             "them no emotion; here they are still counted). Smaller sizes are simulated (made small and enlarged again).",
             "", "### Accuracy and macro-F1", "",
             "| Size | " + " | ".join(f"{m} acc. | {m} F1" for m in MODELS) + " |", "|---|" + "---|" * (2 * len(MODELS))]
    for size in SIZES:
        s = sizes[str(size)]
        lines.append(f"| {size} px | " + " | ".join(f"{s[m]['accuracy']}% | {s[m]['macro_f1']}%" for m in MODELS) + " |")
    plain = report["plain_crop_48"]
    lines += ["", "For comparison, the whole RAF-DB aligned picture (no YuNet, no alignment) at 48 px: " +
              ", ".join(f"{m} {plain[m]['accuracy']}% / F1 {plain[m]['macro_f1']}%" for m in MODELS) + ".", ""]
    if ref:
        lines += ["### Compared with FER2013 (same models, straight faces, original FER2013 labels)", "",
                  "| Size | " + " | ".join(f"{m} FER2013 acc. → RAF-DB acc." for m in MODELS) + " |",
                  "|---|" + "---|" * len(MODELS)]
        for size in SIZES:
            if str(size) in ref:
                lines.append(f"| {size} px | " + " | ".join(
                    f"{ref[str(size)][m]['accuracy']}% → {sizes[str(size)][m]['accuracy']}%" for m in MODELS) + " |")
        lines.append("")
    lines += ["### F1 per emotion (48 px)", "", "| Emotion | " + " | ".join(MODELS) + " |", "|---|" + "---|" * len(MODELS)]
    for emotion in LABELS:
        lines.append(f"| {emotion} | " + " | ".join(f"{sizes['48'][m]['per_emotion_f1'][emotion]}%" for m in MODELS) + " |")
    lines += ["", "### F1 per emotion (20 px)", "", "| Emotion | " + " | ".join(MODELS) + " |", "|---|" + "---|" * len(MODELS)]
    for emotion in LABELS:
        lines.append(f"| {emotion} | " + " | ".join(f"{sizes['20'][m]['per_emotion_f1'][emotion]}%" for m in MODELS) + " |")
    matrix = sizes["48"]["v3+v4b"]["confusion"]
    lines += ["", "### Confusion matrix – v3 + v4b (live mix), 48 px", "",
              "Rows = true RAF-DB emotion, columns = predicted (counts). Chart: `results/raf_db/confusion_v3_v4b.png`. "
              "The matrices of all models and sizes are in `results/raf_db/part1_cross_dataset.json`.", "",
              "| True \\ Predicted | " + " | ".join(LABELS) + " |", "|---|" + "---|" * 7]
    for i, emotion in enumerate(LABELS):
        lines.append(f"| **{emotion}** | " + " | ".join(str(v) for v in matrix[i]) + " |")
    lines.append("")
    lines += later_parts()
    with open(os.path.join(config.BASE_DIR, "results", "raf_db.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def load_json(*parts):
    path = os.path.join(config.BASE_DIR, "results", *parts)
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)


def later_parts():
    """The checks before v5 (tools/datasets/raf_db_checks.py) and the v5 comparison (tools/models/v5_compare.py), when measured."""
    lines = []
    c = load_json("raf_db", "checks_before_v5.json")
    if c:
        a = c["A_fer2013_original"]
        lines += ["## Checks before Part 2", "",
                  "**A. Label check.** v4 and v4b were trained with FER+ votes mapped **by column name** "
                  "(`tools/datasets/prepare_ferplus.py`: neutral → neutral, happiness → happy, surprise → surprise, sadness → sad, "
                  "anger → angry, disgust → disgust, fear → fear; contempt / unknown / not-a-face dropped) into the order of "
                  "`models/labels.json` (surprise = 6, neutral = 4). No mapping bug. F1 per emotion on the FER2013 test set "
                  "(7,178 faces, original labels, pictures as they are):", "",
                  "| Emotion | v3 | v4b | v3 + v4b |", "|---|---|---|---|"]
        lines += [f"| {e} | " + " | ".join(f"{a[m]['per_emotion_f1'][e]}%" for m in ("v3", "v4b", "v3+v4b")) + " |"
                  for e in LABELS]
        lines += [f"| **accuracy / macro-F1** | " + " | ".join(f"{a[m]['accuracy']}% / {a[m]['macro_f1']}%"
                                                              for m in ("v3", "v4b", "v3+v4b")) + " |", "",
                  "Surprise is strong on FER2013 (76.9% for v3 + v4b), so its weakness on RAF-DB is a difference "
                  "between the data sets, not a label bug.", "",
                  "**B. Crop margin** (YuNet box made bigger around its centre, eyes level, v3 + v4b, accuracy / macro-F1):", "",
                  "| Margin | RAF-DB test | FER2013 test |", "|---|---|---|"]
        for m in ("0.0", "0.1", "0.2", "0.3"):
            r, f = c["B_raf_db"]["margins"][m], c["B_fer2013"]["margins"][m]
            lines.append(f"| {'current' if m == '0.0' else f'+{int(float(m) * 100)}%'} | {r['accuracy']}% / {r['macro_f1']}% "
                         f"| {f['accuracy']}% / {f['macro_f1']}% |")
        lines += ["", "A bigger margin does not help on either data set, so the current box is kept (live system "
                  "unchanged). FER2013 pictures are already tight crops, so this test enlarges them with a copied border; "
                  "the small difference to Part 1 comes from rounding the box to whole pixels.", ""]
    v = load_json("model_v5", "comparison.json")
    if v:
        def mean(data_set, model, emotion=None):
            values = [(r[data_set][model]["per_emotion_f1"][emotion] if emotion else r[data_set][model]["macro_f1"])
                      for r in v["rows"]]
            return round(float(np.mean(values)), 1)
        straight = next(r for r in v["rows"] if r["angle"] == 0 and r["size"] == 48)
        sets = (("ferplus", "FER+ test"), ("original", "FER2013 test (original labels)"), ("raf", "RAF-DB test"))
        lines += ["## Part 2 – v5: my CNN fine-tuned on FER+ train + RAF-DB train", "",
                  "`train_model_v5.py`: same architecture, started from v4b, FER+ train (25,293) + RAF-DB train "
                  "(11,045; 10% of RAF-DB train kept for validation), same augmentations as v4b (head turn, far/small "
                  "faces), square-root class weights, best epoch chosen by macro-F1 on the validation faces. Comparison "
                  "by `tools/models/v5_compare.py` (all tables: `results/model_v5/comparison.md`).", "",
                  "| Test set | v3 + v4b straight 48 px | v3 + v5 straight 48 px | v3 + v4b mean macro-F1 (24 sizes × angles) "
                  "| v3 + v5 mean macro-F1 |", "|---|---|---|---|---|"]
        for s, title in sets:
            lines.append(f"| {title} | {straight[s]['v3+v4b']['accuracy']}% / {straight[s]['v3+v4b']['macro_f1']}% | "
                         f"{straight[s]['v3+v5']['accuracy']}% / {straight[s]['v3+v5']['macro_f1']}% | "
                         f"{mean(s, 'v3+v4b')}% | {mean(s, 'v3+v5')}% |")
        lines += ["", "F1 per emotion (straight, 48 px):", "",
                  "| Emotion | FER+ v3 + v4b | FER+ v3 + v5 | RAF-DB v3 + v4b | RAF-DB v3 + v5 |", "|---|---|---|---|---|"]
        lines += [f"| {e} | " + " | ".join(f"{straight[s][m]['per_emotion_f1'][e]}%" for s in ("ferplus", "raf")
                                            for m in ("v3+v4b", "v3+v5")) + " |" for e in LABELS]
        failed = [x for x in v["checks"]["weak_emotions"] + v["checks"]["overall"] if not x["ok"]]
        lines += ["", f"**Rules** (surprise, disgust and fear F1 not lower; mean macro-F1 at most 0.5 point lower, on "
                  f"FER+ and RAF-DB): **{'passed' if v['checks']['passed'] else 'not passed'}**"
                  + (" - " + "; ".join(f"{x['set']} {x.get('emotion', 'macro-F1')} {x.get('where', 'mean')}: "
                                       f"{x['v3+v4b']}% → {x['v3+v5']}%" for x in failed) if failed else "") + ".", "",
                  "**Decision:** " + ("v3 + v5 passed every rule; the switch waits for the student's yes."
                                      if v["checks"]["passed"] else
                                      "v3 + v4b stays live. v5 is much better on RAF-DB but slightly worse on FER+, so it "
                                      "is kept only as a file (`emotion_model_v5_best.keras`) and is not used."), ""]
    t = load_json("model_v5", "three_model_mix.json")
    if t:
        c = t["checks"]
        straight = next(r for r in t["rows"] if r["angle"] == 0 and r["size"] == 48)

        def avg(data_set, model, key):
            return round(float(np.mean([r[data_set][model][key] for r in t["rows"]])), 1)
        yes = lambda ok: "yes" if ok else "**no**"
        lines += ["## Last test – 3-model mix v3 + v4b + v5 (no training)", "",
                  f"`tools/models/v5_mix_test.py`: v3 keeps its head-turn weight, v5 gets **{t['v5_weight']}** (chosen on "
                  "validation faces only, from 0–0.6), v4b the rest. All tables: `results/model_v5/three_model_mix.md`.", "",
                  "| Test set | v3 + v4b straight 48 px | v3 + v4b + v5 straight 48 px | v3 + v4b mean (24 sizes × angles) "
                  "| v3 + v4b + v5 mean |", "|---|---|---|---|---|"]
        for s, title in (("ferplus", "FER+ test"), ("original", "FER2013 test (original labels)"), ("raf", "RAF-DB test")):
            lines.append(f"| {title} | {straight[s]['v3+v4b']['accuracy']}% / {straight[s]['v3+v4b']['macro_f1']}% | "
                         f"{straight[s]['v3+v4b+v5']['accuracy']}% / {straight[s]['v3+v4b+v5']['macro_f1']}% | "
                         f"{avg(s, 'v3+v4b', 'accuracy')}% / {avg(s, 'v3+v4b', 'macro_f1')}% | "
                         f"{avg(s, 'v3+v4b+v5', 'accuracy')}% / {avg(s, 'v3+v4b+v5', 'macro_f1')}% |")
        sp = t["speed"]
        lines += ["", "| Rule | Result | OK? |", "|---|---|---|",
                  f"| FER+ accuracy, straight 48 px ≥ 80.0% | {c['straight_ferplus_accuracy']}% | {yes(c['a_ok'])} |",
                  f"| FER+ mean macro-F1 at most 0.5 lower | {c['ferplus_mean_f1'][0]}% → {c['ferplus_mean_f1'][1]}% | {yes(c['b_ok'])} |",
                  f"| RAF-DB mean macro-F1 better | {c['raf_mean_f1'][0]}% → {c['raf_mean_f1'][1]}% | {yes(c['c_ok'])} |",
                  f"| 25 faces ≥ 6 FPS (same run: v3 + v4b {sp['v3+v4b']['fps']} FPS) | {c['fps']} FPS | {yes(c['fps_ok'])} |", "",
                  "**Decision:** " + ("all rules passed - the switch (`V5_MIX_WEIGHT`) waits for the student's yes."
                                      if c["passed"] else "not all rules passed, so `V5_MIX_WEIGHT` stays 0.0 and "
                                      "**v3 + v4b stays live**."), ""]
    return lines


if __name__ == "__main__":
    if "--markdown" in sys.argv:                     # only rewrite results\raf_db.md from the saved numbers
        with open(os.path.join(OUT, "part1_cross_dataset.json")) as f:
            write_markdown(json.load(f))
    else:
        main()
