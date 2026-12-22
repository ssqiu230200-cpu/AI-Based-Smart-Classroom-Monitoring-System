# ============================================================
# SMART CLASSROOM - Model upgrade: write results\model_v4c\comparison_tables.md from the measured json files
# (kdef_baseline.json, step1_calibration.json, comparison.json, training_history_v4c.csv). Numbers only.
# The short summary + report paragraph are in comparison.md (written by hand from these tables).
#   python tools\models\v4c_report.py
# ============================================================

import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from tools.datasets.prepare_kdef import OUT
from tools.datasets.raf_db_test import LABELS

WATCH = ["angry", "disgust", "fear", "sad"]


def load(name):
    with open(os.path.join(OUT, name)) as f:
        return json.load(f)


def main():
    c, s1 = load("comparison.json"), load("step1_calibration.json")
    opts = c["options"]
    lines = ["# Model upgrade – all tables (made by `tools/models/v4c_report.py` from the measured json files)", "",
             f"Temperatures (fitted on validation): {c['temperatures']}. Best option on VALIDATION: "
             f"**{c['best_on_validation']}**; its bias (tuned on validation, safe): {c['bias']}.", "",
             "## Accuracy / macro-F1 per test set", "", "| Test set | " + " | ".join(opts) + " | Step 1: W | Step 1: W+B safe |",
             "|---|" + "---|" * (len(opts) + 2)]
    for t, row in c["tests"].items():
        s = s1["variants"]
        lines.append(f"| {t} | " + " | ".join(f"{row[o]['accuracy']}% / {row[o]['macro_f1']}%" for o in opts)
                     + f" | {s['W']['tests'][t]['accuracy']}% / {s['W']['tests'][t]['macro_f1']}%"
                     + f" | {s['W+B safe']['tests'][t]['accuracy']}% / {s['W+B safe']['tests'][t]['macro_f1']}% |")
    f = c["tests"]["FER+ straight 48 px"]
    lines += ["", "**80% rule** (FER+ test straight 48 px accuracy ≥ 80.0%): " + "; ".join(
        f"{o} {f[o]['accuracy']}% {'OK' if f[o]['accuracy'] >= 80.0 else '**NO**'}" for o in opts), ""]
    for t, row in c["tests"].items():
        lines += [f"## F1 per emotion – {t}", "", "| Emotion | " + " | ".join(opts) + " |", "|---|" + "---|" * len(opts)]
        for e in LABELS:
            m = "**" if e in WATCH else ""
            lines.append(f"| {m}{e}{m} | " + " | ".join(str(row[o]["per_emotion_f1"][e]) for o in opts) + " |")
        lines.append("")
    lines += ["## ECE (lower = more honest confidence)", "", "| Test set | " + " | ".join(opts) + " |",
              "|---|" + "---|" * len(opts)]
    for t, row in c["tests"].items():
        lines.append(f"| {t} | " + " | ".join(f"{row[o]['ece']}%" for o in opts) + " |")
    new = [m for m in c["temperatures"] if m not in ("v3", "v4b")]
    for m in new:
        lines += ["", f"{m} ECE without → with temperature {c['temperatures'][m]}: " + "; ".join(
            f"{t} {row[m]['ece_before_temperature']}% → {row[m]['ece']}%" for t, row in c["tests"].items())]
    lines += ["", "## Confusion matrices (rows = true, columns = predicted)", ""]
    for t in ("KDEF straight", "KDEF 45 deg", "FER+ straight 48 px", "RAF-DB straight 48 px"):
        for o in (opts[0], c["best_on_validation"]):
            lines += [f"**{t} – {o}**", "", "| true \\ predicted | " + " | ".join(LABELS) + " |", "|---|" + "---|" * 7]
            lines += [f"| {LABELS[i]} | " + " | ".join(map(str, r)) + " |"
                      for i, r in enumerate(c["tests"][t][o]["confusion"])]
            lines.append("")
    lines += ["## Speed (CNN part, 25 faces, mirror averaging on, this laptop)", "",
              "| Option | ms for 25 faces | ms per face | CNN-only FPS (25 faces) |", "|---|---|---|---|"]
    lines += [f"| {o} | {v['ms_25_faces']} | {v['ms_per_face']} | {v['cnn_only_fps_25_faces']} |" for o, v in c["speed"].items()]
    path = os.path.join(OUT, "training_history_v4c.csv")
    if os.path.exists(path):
        with open(path) as fh:
            rows = list(csv.DictReader(fh))
        lines += ["", "## v4c training (validation after every epoch)", "",
                  "| Epoch | Minutes | Mean macro-F1 | FER+ F1 / fear / disgust | RAF-DB F1 / fear / disgust | KDEF F1 / fear / disgust | |",
                  "|---|---|---|---|---|---|---|"]
        lines += [f"| {r['phase']}{r['epoch']} | {r['minutes']} | {r['val_macro_f1']} | "
                  + " | ".join(f"{r[k + '_macro_f1']} / {r[k + '_fear_f1']} / {r[k + '_disgust_f1']}" for k in ("FER+", "RAF-DB", "KDEF"))
                  + f" | {r.get('saved', '')} |" for r in rows]
    with open(os.path.join(OUT, "comparison_tables.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print("written", os.path.join(OUT, "comparison_tables.md"))


if __name__ == "__main__":
    main()
