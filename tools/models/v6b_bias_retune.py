# ============================================================
# SMART CLASSROOM - v3 + v6b: re-tune ONLY the fear, sad and angry bias (no training)
#
# Grid over the bias of fear, sad and angry (other emotions and the weights stay as tuned). Chosen on VALIDATION only:
#   FER+ validation accuracy >= the same floor as before (v3 + v4b, 79.14%), validation angry F1 not lower,
#   then the best mean of validation fear F1 + sad F1 (FER+, RAF-DB and KDEF validation).
# Then ONE check on the test sets. The student's rule to keep it: FER+ test >= 80.0%, angry F1 not lower,
# fear AND sad F1 higher (FER+ test). Otherwise the current tuning stays.
# Output: results\model_v6b\bias_retune.json / .md (numbers only)
#   python tools\models\v6b_bias_retune.py
# ============================================================

import itertools
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from models.classifier import temper
from tools.models.final_candidates import candidate, fer_val_accuracy, mix
from tools.datasets.prepare_ferplus import DATA
from tools.datasets.prepare_kdef import KDEF_DATA
from tools.datasets.prepare_raf_db import RAF_DATA
from tools.datasets.raf_db_test import LABELS, probabilities
from tools.models.step1_calibration import report, straight_by_yaw
from tools.models.v4b_compare import turned
from tools.models.v6b_compare import OUT, angry_sad, load_runs, test_sets

STEPS = np.round(np.arange(-0.6, 0.61, 0.1), 1)        # change to the current bias
CHANGE = ("fear", "sad", "angry")


def per_emotion(val, c, sets=("fer_0", "raf", "kdef")):
    """Mean validation F1 per emotion over the given validation sets."""
    f1 = [report(mix(val[s]["p"], c, val[s]["straight"]), val[s]["truth"])["per_emotion_f1"] for s in sets]
    return {e: float(np.mean([f[e] for f in f1])) for e in LABELS}


def main():
    with open(os.path.join(OUT, "comparison.json")) as f:
        comparison = json.load(f)
    current = next(c for c in comparison["candidates"] if c["name"].startswith("v3 + v6b tuned"))
    temps = comparison["temperatures"]
    floor = comparison["fer_val_floor"]
    runs = load_runs(("v3", "v6b"))
    fer, raf_val, kdef = (dict(np.load(p)) for p in (DATA, RAF_DATA, KDEF_DATA))
    usable, kv = fer["val_usable"], kdef["part"] == "val"
    raw = {"fer_0": (fer["val_x"][usable], fer["val_soft"][usable].argmax(axis=1), True),
           "fer_45": (turned(fer["val_x"][usable], 45, seed=101), fer["val_soft"][usable].argmax(axis=1), False),
           "kdef": (kdef["x"][kv], kdef["label"][kv], None),
           "raf": (raf_val["val_x"], raf_val["val_label"], True)}
    val = {}
    for s, (x, y, st) in raw.items():
        straight = np.array(straight_by_yaw(kdef["yaw"][kv])) if st is None else np.full(len(y), st)
        val[s] = {"p": {m: temper(probabilities(runs[m], x), temps[m]) for m in runs}, "truth": y, "straight": straight}

    base = per_emotion(val, current)
    best, best_score, tried = None, base["fear"] + base["sad"], 0
    for steps in itertools.product(STEPS, repeat=3):
        bias = list(current["bias"])
        for e, d in zip(CHANGE, steps):
            bias[LABELS.index(e)] = round(float(bias[LABELS.index(e)] + d), 1)
        c = candidate("retuned", ("v3", "v6b"), current["weights"], bias)
        tried += 1
        if fer_val_accuracy(val, c) < floor:
            continue
        f1 = per_emotion(val, c)
        if f1["angry"] < base["angry"] or f1["fear"] <= base["fear"] or f1["sad"] <= base["sad"]:
            continue
        if f1["fear"] + f1["sad"] > best_score + 1e-9:
            best, best_score = c, f1["fear"] + f1["sad"]
    print(f"tried {tried} bias sets on validation; best {best['bias'] if best else None}", flush=True)

    result = {"current": {"bias": current["bias"], "validation_f1": base}, "floor": floor, "tried": tried,
              "retuned": None, "kept": False}
    if best:
        result["retuned"] = {"bias": best["bias"], "validation_f1": per_emotion(val, best),
                             "validation_fer_accuracy": round(fer_val_accuracy(val, best), 2), "tests": {}}
        tests = test_sets()
        for name, (x, y, st) in tests.items():
            p = {m: temper(probabilities(runs[m], x), temps[m]) for m in runs}
            r = report(mix(p, best, st), y)
            r.pop("ece", None)
            r.update(angry_sad(r["confusion"]))
            result["retuned"]["tests"][name] = r
        old, new = current["tests"]["FER+ test"], result["retuned"]["tests"]["FER+ test"]
        o, n = old["per_emotion_f1"], new["per_emotion_f1"]
        result["kept"] = bool(new["accuracy"] >= 80.0 and n["angry"] >= o["angry"]
                              and n["fear"] > o["fear"] and n["sad"] > o["sad"])
    with open(os.path.join(OUT, "bias_retune.json"), "w") as f:
        json.dump(result, f, indent=2)
    write_markdown(result, current)
    print("KEPT" if result["kept"] else "NOT kept - current tuning stays", flush=True)
    if result["kept"]:
        save_candidate()


RETUNED = "v3 + v6b retuned (live)"


def save_candidate():
    """Adds the kept re-tuned mix to comparison.json as its own candidate (the AI Model page reads it).
    ms_per_face: the same two CNNs as "v3 + v6b tuned" (the bias is one multiplication per face, not measurable)."""
    with open(os.path.join(OUT, "bias_retune.json")) as f:
        result = json.load(f)
    path = os.path.join(OUT, "comparison.json")
    with open(path) as f:
        comparison = json.load(f)
    tuned = next(c for c in comparison["candidates"] if c["name"].startswith("v3 + v6b tuned"))
    comparison["candidates"] = [c for c in comparison["candidates"] if c["name"] != RETUNED]
    comparison["candidates"].append({"name": RETUNED, "models": tuned["models"], "weights": tuned["weights"],
                                     "bias": [float(b) for b in result["retuned"]["bias"]],
                                     "tests": result["retuned"]["tests"], "ms_per_face": tuned.get("ms_per_face")})
    with open(path, "w") as f:
        json.dump(comparison, f, indent=2)
    print("saved as a candidate in comparison.json:", RETUNED)


def write_markdown(result, current):
    lines = ["# v3 + v6b: re-tune of the fear / sad / angry bias (no training)", "",
             "Made by `tools/models/v6b_bias_retune.py`. Chosen on VALIDATION only (FER+ val accuracy >= "
             f"{result['floor']}%, val angry F1 not lower, best val fear + sad F1); {result['tried']} bias sets tried.", "",
             f"- Current bias: {current['bias']}",
             f"- Re-tuned bias: {result['retuned']['bias'] if result['retuned'] else 'none passed the validation rules'}", ""]
    if result["retuned"]:
        lines += ["| Test set | current: acc / F1 / angry / fear / sad F1 / angry->sad | re-tuned: acc / F1 / angry / fear / sad F1 / angry->sad |",
                  "|---|---|---|"]
        for t, r in result["retuned"]["tests"].items():
            o = current["tests"][t]
            fmt = lambda x: (f"{x['accuracy']} / {x['macro_f1']} / {x['per_emotion_f1']['angry']} / "  # noqa: E731
                             f"{x['per_emotion_f1']['fear']} / {x['per_emotion_f1']['sad']} / {x['angry_as_sad_pct']}%")
            lines.append(f"| {t} | {fmt(o)} | {fmt(r)} |")
    lines += ["", f"**Decision:** {'KEPT (all rules met on FER+ test)' if result['kept'] else 'NOT kept - the current tuning stays'}."]
    with open(os.path.join(OUT, "bias_retune.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    if "--save" in sys.argv:          # only add the kept result to comparison.json again (no new tuning)
        save_candidate()
    else:
        main()
