# ============================================================
# SMART CLASSROOM - Upgrade Step D: engagement accuracy against human observers (for Chapter 4)
# Reads the observer ratings from the REAL database (read-only, nothing is changed) and writes
# results\engagement_evaluation.md: observer agreement, emotion_only vs multi_cue (accuracy, macro-F1,
# Cohen's kappa, 2 classes and 3 levels) and the comparison with two recent papers.
# Without real ratings it says so - it never makes numbers up.
#
#   python tools\evaluation\engagement_eval.py
# ============================================================

import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from web.observer_eval import evaluate

OUTPUT = os.path.join("results", "engagement_evaluation.md")

# The two papers named in the upgrade plan, with the accuracy given there. Check the exact references
# (authors, title, journal) before they go into the report.
PAPERS = [
    ("ETASR 2025", "emotion + head pose", "88%", "see the paper"),
    ("EngageSense 2025", "gaze + posture", "90%", "see the paper"),
]


def read_ratings(path):
    """All observer ratings of real lessons, read-only (the file is opened with mode=ro)."""
    if not os.path.exists(path):
        return []
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        found = connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'observer_ratings'").fetchone()
        if not found:
            return []
        return [dict(row) for row in connection.execute(
            "SELECT r.* FROM observer_ratings r JOIN sessions s ON s.id = r.session_id WHERE s.demo = 0 ORDER BY r.time")]
    finally:
        connection.close()


def table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return "\n".join(lines + ["| " + " | ".join(str(c) for c in row) + " |" for row in rows])


def fmt(value, suffix="%"):
    return "–" if value is None else f"{value}{suffix}"


def write(report):
    parts = ["# Engagement accuracy against human observers (upgrade Step D)", "",
             "Written by `tools/evaluation/engagement_eval.py` from the real database (read-only). Method: "
             "`results/observer_protocol.md`. Code: `web/observer_eval.py`.", ""]
    if not report["ratings"]:
        parts += ["**No observer ratings yet.** Run the observer study in real lessons "
                  "(`results/observer_protocol.md`), then run this tool again. The tables below stay empty until "
                  "then - no numbers are made up.", ""]
    else:
        parts += [f"Ratings: **{report['ratings']}** · lessons: **{report['lessons']}** · observers: "
                  f"**{', '.join(report['observers'])}** · student-rounds rated: **{report['students_rated']}** · "
                  f"ground truth: **{report['truth']}**.", ""]
    parts += ["## Observer agreement", ""]
    a = report["agreement"]
    parts += [table(["Students rated by both", "Same level", "Cohen's kappa (3 levels)", "Cohen's kappa (engaged / not)"],
                    [[a["n"], fmt(a["same_level_pct"]), a["kappa_three"], a["kappa_two"]] if a else ["–"] * 4]), "",
              "Kappa: < 0.20 slight, 0.21–0.40 fair, 0.41–0.60 moderate, 0.61–0.80 substantial, > 0.80 almost "
              "perfect (Landis & Koch, 1977).", "",
              "## System vs observers (ablation: emotion only vs multi-cue)", ""]
    rows = []
    for model, name in (("emotion_only", "Emotion only (my CNN)"), ("multi_cue", "Multi-cue (my CNN + head direction)")):
        m = report["models"].get(model)
        two, three = (m["two"], m["three"]) if m else ({}, {})
        rows.append([name, m["n"] if m else "–",
                     fmt(two.get("accuracy")), fmt(two.get("macro_f1")), fmt(two.get("kappa"), ""),
                     fmt(three.get("accuracy")), fmt(three.get("macro_f1")), fmt(three.get("kappa"), "")])
    parts += [table(["Rule", "n", "2 classes: accuracy", "macro-F1", "kappa", "3 levels: accuracy", "macro-F1", "kappa"],
                    rows), "",
              "2 classes = engaged (High + Medium) / not engaged (Low), the same rule as the dashboard. "
              "Multi-cue needs `HEAD_POSE = True` during the lessons; without it only emotion only has answers.", "",
              "## Comparison with recent work (different data - read with care)", ""]
    mine = report["models"].get("multi_cue") or report["models"].get("emotion_only")
    parts += [table(["System", "Cues", "Accuracy (2 classes)", "Data"],
                    [list(p) for p in PAPERS] + [["This project", "my CNN emotion + head direction (YuNet points)",
                                                   fmt(mine and mine["two"]["accuracy"]),
                                                   "real lessons, 2 observers (this study)"]]), "",
              "The numbers are **not directly comparable**: each study uses different students, cameras, labels "
              "(who decides what \"engaged\" means) and class sizes. This project uses a CNN trained only on FER2013 "
              "faces and is checked against two observers in a real classroom. The papers' accuracies are the ones "
              "given in the upgrade plan: check them and the exact references (authors, title, journal, data set) "
              "before using them in the report.", ""]
    os.makedirs("results", exist_ok=True)
    with open(OUTPUT, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))


def main():
    report = evaluate(read_ratings(config.REAL_DATABASE_PATH))
    write(report)
    print(f"{report['ratings']} ratings from {report['lessons']} lessons. Saved {OUTPUT}")


if __name__ == "__main__":
    main()
