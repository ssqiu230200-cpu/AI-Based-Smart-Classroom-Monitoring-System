# ============================================================
# SMART CLASSROOM - poster table for the LIVE model (v3 + v6b, re-tuned bias), 2026-11-23
#   - per-emotion F1 on FER+ test and RAF-DB test: read from results\model_v6b\bias_retune.json (measured before)
#   - NEW: accuracy + per-emotion F1 on the FER2013 test set with the ORIGINAL FER2013 labels (7,178 faces)
# Numbers only, the models are only read (never changed or saved).
#   python tools\models\v6b_poster_numbers.py
# ============================================================

import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from models.classifier import temper                        # noqa: E402
from tools.models.final_candidates import mix                    # noqa: E402
from tools.datasets.prepare_ferplus import DATA                    # noqa: E402
from tools.datasets.raf_db_test import LABELS, probabilities       # noqa: E402
from tools.models.step1_calibration import report                # noqa: E402
from tools.models.v6b_bias_retune import RETUNED                 # noqa: E402
from tools.models.v6b_compare import OUT, load_runs              # noqa: E402


def main():
    with open(os.path.join(OUT, "comparison.json")) as f:
        comparison = json.load(f)
    live = next(c for c in comparison["candidates"] if c["name"] == RETUNED)
    with open(os.path.join(OUT, "bias_retune.json")) as f:
        tests = json.load(f)["retuned"]["tests"]

    runs = load_runs(("v3", "v6b"))
    fer = dict(np.load(DATA))
    x, y = fer["test_x"], fer["test_label"]                 # all 7,178 FER2013 test faces, original labels
    p = {m: temper(probabilities(runs[m], x), comparison["temperatures"][m]) for m in runs}
    original = report(mix(p, live, np.ones(len(y), bool)), y)

    result = {"model": RETUNED, "fer2013_original": {"faces": int(len(y)), "accuracy": original["accuracy"],
                                                    "macro_f1": original["macro_f1"],
                                                    "per_emotion_f1": original["per_emotion_f1"]},
              "ferplus_test": {k: tests["FER+ test"][k] for k in ("accuracy", "macro_f1", "per_emotion_f1")},
              "rafdb_test": {k: tests["RAF-DB test"][k] for k in ("accuracy", "macro_f1", "per_emotion_f1")}}
    with open(os.path.join(OUT, "poster_table.json"), "w") as f:
        json.dump(result, f, indent=2)

    o, fp, rd = result["fer2013_original"], result["ferplus_test"], result["rafdb_test"]
    lines = ["# Poster table - live model v3 + v6b (re-tuned), F1 per emotion in %", "",
             "| Emotion | FER+ test (FER2013 images, FER+ labels) | RAF-DB test | FER2013 test (original labels) |",
             "|---|---|---|---|"]
    for e in LABELS:
        lines.append(f"| {e.capitalize()} | {fp['per_emotion_f1'][e]} | {rd['per_emotion_f1'][e]} | {o['per_emotion_f1'][e]} |")
    lines += [f"| **Macro-F1** | {fp['macro_f1']} | {rd['macro_f1']} | {o['macro_f1']} |",
              f"| **Accuracy** | {fp['accuracy']} | {rd['accuracy']} | {o['accuracy']} |", "",
              f"FER2013 original labels: all {o['faces']:,} test faces (public + private test). "
              "FER+ test = the FER2013 test faces with a clear FER+ label. Measured on this laptop; no model was changed."]
    with open(os.path.join(OUT, "poster_table.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
