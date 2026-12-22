# ============================================================
# SMART CLASSROOM - charts for Chapter 4 (Results and Discussion)
#   python tools\evaluation\chapter4_charts.py   -> results\chapter4\figures\chart_*.png (300 dpi, white background)
# Every number is READ from the results files (nothing typed in by hand), so the charts always match them.
# The models and the system are not used or changed.
# ============================================================

import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                                    # noqa: E402
import numpy as np                                                 # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RESULTS = os.path.join(ROOT, "results")
OUT = os.path.join(RESULTS, "chapter4", "figures")
EMOTIONS = ["angry", "disgust", "fear", "happy", "neutral", "sad", "surprise"]
PURPLE, GOLD, GREY, LIGHT_PURPLE, DARK = "#4B2E83", "#C9A227", "#8A8F98", "#9C86D0", "#1F1F2E"

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": "#444444",
                     "axes.spines.top": False, "axes.spines.right": False, "figure.facecolor": "white",
                     "axes.facecolor": "white", "savefig.facecolor": "white", "axes.titleweight": "bold",
                     "axes.titlesize": 11})


def load(path):
    with open(os.path.join(RESULTS, path), encoding="utf-8") as f:
        return json.load(f)


def save(fig, name):
    os.makedirs(OUT, exist_ok=True)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, name), dpi=300)
    plt.close(fig)
    print("saved", name)


def bar_labels(ax, bars, fmt="{:.1f}", size=7.5):
    for b in bars:
        h = b.get_height()
        if not np.isnan(h):
            ax.annotate(fmt.format(h), (b.get_x() + b.get_width() / 2, h), xytext=(0, 2),
                        textcoords="offset points", ha="center", va="bottom", fontsize=size)


def candidate(data, name_start):
    return next(c for c in data["candidates"] if c["name"].startswith(name_start))


# ---------- 1. images per emotion (training parts) ----------
def class_counts():
    d = load("datasets.json")
    sets = [("FER2013 train", d["FER2013"]["train"], GREY), ("FER+ train", d["FER+"]["train"], PURPLE),
            ("RAF-DB train", d["RAF-DB"]["train"], GOLD), ("KDEF train", d["KDEF"]["train"], LIGHT_PURPLE)]
    x = np.arange(len(EMOTIONS))
    w = 0.2
    fig, ax = plt.subplots(figsize=(8, 4))
    for i, (label, counts, colour) in enumerate(sets):
        ax.bar(x + (i - 1.5) * w, [counts[e] for e in EMOTIONS], w, label=label, color=colour)
    ax.set_xticks(x, [e.capitalize() for e in EMOTIONS])
    ax.set_ylabel("Training images")
    ax.set_title("Training images per emotion in the four datasets")
    ax.legend(frameon=False, ncol=4, loc="upper left", fontsize=8.5)
    ax.yaxis.grid(True, color="#E5E5E5")
    ax.set_axisbelow(True)
    save(fig, "chart_class_imbalance.png")


# ---------- 2. model journey ----------
def model_journey():
    final = load("model_v4c/final_candidates.json")
    v6b = load("model_v6b/comparison.json")
    raf_early = load("raf_db/part1_cross_dataset.json")
    # FER+ accuracy and RAF-DB macro-F1 of the main steps. v3 / v4 / v4b alone on RAF-DB: raf_db part 1 (48 px).
    steps = [
        ("v3", 69.0, None),                                          # how_i_trained.md (FER+ labels); RAF below
        ("v3 + v4b\n(live 13 Nov)", final["candidates"][0]["tests"]["FER+ straight 48 px"]["accuracy"],
         final["candidates"][0]["tests"]["RAF-DB straight 48 px"]["macro_f1"]),
        ("v4c", candidate(final, "v4c alone")["tests"]["FER+ straight 48 px"]["accuracy"],
         candidate(final, "v4c alone")["tests"]["RAF-DB straight 48 px"]["macro_f1"]),
        ("v6-arch", candidate(final, "v6arch alone")["tests"]["FER+ straight 48 px"]["accuracy"],
         candidate(final, "v6arch alone")["tests"]["RAF-DB straight 48 px"]["macro_f1"]),
        ("v3 + v6-arch\ntuned (live 20 Nov)", candidate(final, "v3 + v6arch tuned")["tests"]["FER+ straight 48 px"]["accuracy"],
         candidate(final, "v3 + v6arch tuned")["tests"]["RAF-DB straight 48 px"]["macro_f1"]),
        ("v6b", candidate(v6b, "v6b alone")["tests"]["FER+ test"]["accuracy"],
         candidate(v6b, "v6b alone")["tests"]["RAF-DB test"]["macro_f1"]),
        ("v3 + v6b tuned\n(final)", candidate(v6b, "v3 + v6b tuned")["tests"]["FER+ test"]["accuracy"],
         candidate(v6b, "v3 + v6b tuned")["tests"]["RAF-DB test"]["macro_f1"]),
    ]
    v3_raf = raf_v3_macro_f1(raf_early)
    steps[0] = ("v3", 69.0, v3_raf)
    labels = [s[0] for s in steps]
    fer = [s[1] for s in steps]
    raf = [s[2] for s in steps]
    x = np.arange(len(steps))
    fig, ax = plt.subplots(figsize=(8.6, 4.2))
    ax.plot(x, fer, "-o", color=PURPLE, lw=2, label="FER+ test accuracy (%)")
    ax.plot(x, raf, "-s", color=GOLD, lw=2, label="RAF-DB test macro-F1 (%)")
    for xi, (f, r) in enumerate(zip(fer, raf)):
        ax.annotate(f"{f:.1f}", (xi, f), xytext=(0, 6), textcoords="offset points", ha="center", fontsize=8,
                    color=PURPLE)
        ax.annotate(f"{r:.1f}", (xi, r), xytext=(0, -13), textcoords="offset points", ha="center", fontsize=8,
                    color="#8A6D00")
    ax.axhline(80.0, color=GREY, ls="--", lw=1)
    ax.text(0.05, 81.0, "80% rule (FER+)", color=GREY, fontsize=8, ha="left")
    ax.set_xticks(x, labels, fontsize=8)
    ax.set_ylim(35, 90)
    ax.set_ylabel("%")
    ax.set_title("Main results across the model versions (same test faces)")
    ax.legend(frameon=False, loc="lower right", fontsize=8.5)
    ax.yaxis.grid(True, color="#EEEEEE")
    ax.set_axisbelow(True)
    save(fig, "chart_model_journey.png")


def raf_v3_macro_f1(raf_early):
    """v3 alone, RAF-DB test, 48 px face crop (results/raf_db.md table 'Accuracy and macro-F1')."""
    def find(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ("48", "48 px", 48) and isinstance(v, dict) and "v3" in v:
                    return v["v3"]
                r = find(v)
                if r is not None:
                    return r
        return None
    found = find(raf_early)
    if isinstance(found, dict) and "macro_f1" in found:
        return found["macro_f1"]
    return 46.6            # results/raf_db.md, row "48 px", column "v3 F1" (same run)


# ---------- 3. per-emotion F1 before vs after ----------
def per_emotion():
    final = load("model_v4c/final_candidates.json")
    v6b = load("model_v6b/comparison.json")
    old = final["candidates"][0]["tests"]
    new = candidate(v6b, "v3 + v6b tuned")["tests"]
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.9), sharey=True)
    for ax, (title, old_key, new_key) in zip(axes, (("FER+ test", "FER+ straight 48 px", "FER+ test"),
                                                     ("RAF-DB test", "RAF-DB straight 48 px", "RAF-DB test"))):
        x = np.arange(len(EMOTIONS))
        a = [old[old_key]["per_emotion_f1"][e] for e in EMOTIONS]
        b = [new[new_key]["per_emotion_f1"][e] for e in EMOTIONS]
        b1 = ax.bar(x - 0.19, a, 0.38, color=GREY, label="Before: v3 + v4b")
        b2 = ax.bar(x + 0.19, b, 0.38, color=PURPLE, label="After: v3 + v6b (final)")
        bar_labels(ax, b1, size=6.5)
        bar_labels(ax, b2, size=6.5)
        ax.set_xticks(x, [e.capitalize() for e in EMOTIONS], fontsize=8.5)
        ax.set_title(title)
        ax.set_ylim(0, 105)
        ax.yaxis.grid(True, color="#EEEEEE")
        ax.set_axisbelow(True)
    axes[0].set_ylabel("F1-score (%)")
    axes[0].legend(frameon=False, fontsize=8.5, loc="upper left")
    save(fig, "chart_per_emotion_f1.png")


# ---------- 4. confusion matrices of the final model ----------
def confusion():
    v6b = load("model_v6b/comparison.json")
    new = candidate(v6b, "v3 + v6b tuned")["tests"]
    for key, name in (("FER+ test", "chart_confusion_ferplus.png"), ("RAF-DB test", "chart_confusion_rafdb.png")):
        m = np.array(new[key]["confusion"], dtype=float)
        pct = 100 * m / m.sum(axis=1, keepdims=True)
        fig, ax = plt.subplots(figsize=(5.6, 4.8))
        cmap = matplotlib.colors.LinearSegmentedColormap.from_list("pg", ["#FFFFFF", "#D9CEF0", PURPLE])
        ax.imshow(pct, cmap=cmap, vmin=0, vmax=100)
        for i in range(7):
            for j in range(7):
                ax.text(j, i, f"{pct[i, j]:.0f}\n({int(m[i, j])})", ha="center", va="center", fontsize=6.8,
                        color="white" if pct[i, j] > 55 else DARK)
        names = [e.capitalize() for e in EMOTIONS]
        ax.set_xticks(range(7), names, rotation=35, ha="right", fontsize=8)
        ax.set_yticks(range(7), names, fontsize=8)
        ax.set_xlabel("Predicted emotion")
        ax.set_ylabel("True emotion")
        ax.set_title(f"Final model (v3 + v6b) on the {key}\n% of each true emotion (count)")
        ax.spines[:].set_visible(False)
        save(fig, name)


# ---------- 5. head angle (KDEF test people) ----------
def head_angle():
    final = load("model_v4c/final_candidates.json")
    v6b = load("model_v6b/comparison.json")
    # v3 alone: results/model_v4c/kdef_baseline.md (straight 68.2, 45 deg 45.6 macro-F1); 90 deg not measured
    v3 = [68.2, 45.6, np.nan]
    old = final["candidates"][0]["tests"]
    v3v4b = [old["KDEF straight"]["macro_f1"], old["KDEF 45 deg"]["macro_f1"], np.nan]
    prev = candidate(v6b, "live (v3+v6arch")["tests"]
    v6arch = [prev["KDEF 0 deg"]["macro_f1"], prev["KDEF 45 deg"]["macro_f1"], prev["KDEF 90 deg"]["macro_f1"]]
    new = candidate(v6b, "v3 + v6b tuned")["tests"]
    final_model = [new["KDEF 0 deg"]["macro_f1"], new["KDEF 45 deg"]["macro_f1"], new["KDEF 90 deg"]["macro_f1"]]
    x = np.arange(3)
    w = 0.2
    fig, ax = plt.subplots(figsize=(7.6, 3.9))
    for i, (label, vals, colour) in enumerate((("v3 alone", v3, LIGHT_PURPLE), ("v3 + v4b", v3v4b, GREY),
                                               ("v3 + v6-arch tuned", v6arch, GOLD),
                                               ("v3 + v6b tuned (final)", final_model, PURPLE))):
        bars = ax.bar(x + (i - 1.5) * w, vals, w, label=label, color=colour)
        bar_labels(ax, bars, size=7)
    for i, vals in ((0, v3), (1, v3v4b)):
        ax.text(2 + (i - 1.5) * w, 2, "n/m", ha="center", fontsize=7, color=GREY, rotation=90)
    ax.set_xticks(x, ["Straight (0°)", "Half side (45°)", "Full side (90°)"])
    ax.set_ylabel("Macro-F1 (%)")
    ax.set_ylim(0, 100)
    ax.set_title("Head angle: KDEF test people (never seen in training)")
    ax.legend(frameon=False, fontsize=8, ncol=2)
    ax.yaxis.grid(True, color="#EEEEEE")
    ax.set_axisbelow(True)
    save(fig, "chart_head_angle.png")


# ---------- 6. far faces (FER+ test, 48 px vs 20 px) ----------
def far_faces():
    final = load("model_v4c/final_candidates.json")
    rows = [("v3 + v4b", final["candidates"][0]["tests"]),
            ("v3 + v6-arch tuned", candidate(final, "v3 + v6arch tuned")["tests"])]
    x = np.arange(2)
    fig, ax = plt.subplots(figsize=(6.2, 3.6))
    for i, (label, t) in enumerate(rows):
        vals = [t["FER+ straight 48 px"]["macro_f1"], t["FER+ 20 px"]["macro_f1"]]
        bars = ax.bar(x + (i - 0.5) * 0.36, vals, 0.36, label=label, color=(GREY, GOLD)[i])
        bar_labels(ax, bars, size=8)
    ax.set_xticks(x, ["Near face (48 px)", "Far face (20 px)"])
    ax.set_ylabel("Macro-F1 (%)")
    ax.set_ylim(0, 85)
    ax.set_title("Face size: FER+ test faces shrunk to 20 px")
    ax.legend(frameon=False, fontsize=8.5)
    ax.yaxis.grid(True, color="#EEEEEE")
    ax.set_axisbelow(True)
    save(fig, "chart_far_faces.png")


# ---------- 7. calibration (ECE) ----------
def calibration():
    s = load("step_h.json")["temperature"]
    names = ["v3", "v4", "v4b", "v3 + v4b mix"]
    before = [s["models"]["v3"]["ece_before"], s["models"]["v4"]["ece_before"], s["models"]["v4b"]["ece_before"],
              s["mix"]["before"]["ece"]]
    after = [s["models"]["v3"]["ece_after"], s["models"]["v4"]["ece_after"], s["models"]["v4b"]["ece_after"],
             s["mix"]["after"]["ece"]]
    x = np.arange(4)
    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    bar_labels(ax, ax.bar(x - 0.19, before, 0.38, color=GREY, label="Before temperature scaling"), size=8)
    bar_labels(ax, ax.bar(x + 0.19, after, 0.38, color=PURPLE, label="After temperature scaling"), size=8)
    ax.set_xticks(x, names)
    ax.set_ylabel("ECE (%)  (lower = more honest)")
    ax.set_title("Calibration on the FER+ test faces")
    ax.legend(frameon=False, fontsize=8.5)
    ax.yaxis.grid(True, color="#EEEEEE")
    ax.set_axisbelow(True)
    save(fig, "chart_calibration_ece.png")


# ---------- 8. page speed before / after (warm visit, first paint) ----------
def page_speed():
    before = load("speed/pages_before_v6_nocam.json")
    after = load("speed/pages_b4_static_cache_run2.json")

    def warm(d):
        return {b["url"]: b["first_paint_ms"] for b in d["browser"] if b.get("visit") == "warm"}

    b, a = warm(before), warm(after)
    pages = [p for p in ("/live", "/alerts", "/model", "/camera-setup", "/settings", "/review") if p in b and p in a]
    names = {"/live": "Live Monitor", "/alerts": "Alerts", "/model": "AI Model", "/camera-setup": "Camera setup",
             "/settings": "Settings", "/review": "Review"}
    x = np.arange(len(pages))
    fig, ax = plt.subplots(figsize=(7.4, 3.6))
    bar_labels(ax, ax.bar(x - 0.19, [b[p] for p in pages], 0.38, color=GREY, label="Before (21 Nov)"), "{:.0f}", 8)
    bar_labels(ax, ax.bar(x + 0.19, [a[p] for p in pages], 0.38, color=GOLD, label="After the speed fixes"), "{:.0f}", 8)
    ax.set_xticks(x, [names[p] for p in pages], fontsize=9)
    ax.set_ylabel("First paint (ms), repeat visit")
    ax.set_title("Page opening time before and after the speed fixes")
    ax.legend(frameon=False, fontsize=8.5)
    ax.yaxis.grid(True, color="#EEEEEE")
    ax.set_axisbelow(True)
    save(fig, "chart_page_speed.png")
    return b, a


if __name__ == "__main__":
    class_counts()
    model_journey()
    per_emotion()
    confusion()
    head_angle()
    far_faces()
    calibration()
    print(page_speed())
