# ============================================================
# SMART CLASSROOM - Observer study (upgrade Step D): how well does the system's engagement agree with people?
#
# Two observers (O1, O2) sit in a real lesson. Every round (2 minutes) each rates every visible student by the
# anonymous ID on the camera (S01, S02 ...) as High / Medium / Low - without seeing the system's answer
# (the camera shows neutral white boxes). With every rating the system's two answers of that moment are saved:
#   emotion_only = my CNN's emotion -> level (as before)      multi_cue = emotion + head direction (Step A)
#
# Ground truth ("consensus"): a student in a round that BOTH observers rated with the SAME level.
# (With only one observer, that observer's ratings are used and the report says so.)
# Measures, like recent engagement papers:
#   3 levels: High / Medium / Low          2 classes: engaged (High + Medium) / not engaged (Low)
#   accuracy, macro-F1, Cohen's kappa (agreement beyond chance; 0 = chance, 1 = perfect)
# Observer agreement: Cohen's kappa between O1 and O2 on the students both rated in the same round.
# Numbers only. Every formula is written out here (no library), so it can be explained.
# ============================================================

from collections import Counter

LEVELS = ("High", "Medium", "Low")
CLASSES = ("engaged", "not engaged")
MODELS = ("emotion_only", "multi_cue")


def two_class(level):
    """High / Medium = engaged (participating), Low = not engaged - the same rule as the dashboard."""
    return "engaged" if level in ("High", "Medium") else "not engaged"


def accuracy(truth, predicted):
    return sum(t == p for t, p in zip(truth, predicted)) / len(truth) if truth else None


def macro_f1(truth, predicted, labels):
    """Average of the F1 score of every label (F1 = 2 x precision x recall / (precision + recall)).
    Labels that never appear (neither true nor predicted) are left out."""
    scores = []
    for label in labels:
        tp = sum(t == label and p == label for t, p in zip(truth, predicted))
        fp = sum(t != label and p == label for t, p in zip(truth, predicted))
        fn = sum(t == label and p != label for t, p in zip(truth, predicted))
        if tp + fp + fn == 0:
            continue
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        scores.append(2 * precision * recall / (precision + recall) if precision + recall else 0.0)
    return sum(scores) / len(scores) if scores else None


def cohen_kappa(first, second, labels):
    """Cohen's kappa = (observed agreement - agreement expected by chance) / (1 - chance agreement)."""
    n = len(first)
    if n == 0:
        return None
    observed = sum(a == b for a, b in zip(first, second)) / n
    count_a, count_b = Counter(first), Counter(second)
    chance = sum(count_a[label] * count_b[label] for label in labels) / (n * n)
    if chance >= 1:
        return 1.0 if observed == 1 else 0.0
    return (observed - chance) / (1 - chance)


def scores(truth, predicted):
    """3-level and 2-class accuracy, macro-F1 and kappa (in %, kappa 0-1), rounded for the report."""
    def pct(value):
        return None if value is None else round(100 * value, 1)

    def k(value):
        return None if value is None else round(value, 2)
    truth2, predicted2 = [two_class(t) for t in truth], [two_class(p) for p in predicted]
    return {"n": len(truth),
            "three": {"accuracy": pct(accuracy(truth, predicted)), "macro_f1": pct(macro_f1(truth, predicted, LEVELS)),
                      "kappa": k(cohen_kappa(truth, predicted, LEVELS))},
            "two": {"accuracy": pct(accuracy(truth2, predicted2)), "macro_f1": pct(macro_f1(truth2, predicted2, CLASSES)),
                    "kappa": k(cohen_kappa(truth2, predicted2, CLASSES))}}


def evaluate(ratings):
    """ratings: rows of the observer_ratings table. Returns everything the report and the page show."""
    items = {}                                   # (lesson, round, student) -> {observer: row}
    for row in ratings:
        items.setdefault((row["session_id"], row["round"], row["anon_id"]), {})[row["observer"]] = row
    observers = sorted({row["observer"] for row in ratings})
    report = {"ratings": len(ratings), "lessons": len({row["session_id"] for row in ratings}),
              "observers": observers, "students_rated": len(items), "agreement": None, "truth": None, "models": {}}

    # 1. How much do the two observers agree? (students both rated in the same round)
    both = [rated for rated in items.values() if "O1" in rated and "O2" in rated]
    if both:
        o1, o2 = [r["O1"]["rating"] for r in both], [r["O2"]["rating"] for r in both]
        report["agreement"] = {"n": len(both),
                               "same_level_pct": round(100 * accuracy(o1, o2), 1),
                               "kappa_three": round(cohen_kappa(o1, o2, LEVELS), 2),
                               "kappa_two": round(cohen_kappa([two_class(x) for x in o1], [two_class(x) for x in o2],
                                                              CLASSES), 2)}

    # 2. Ground truth: both observers agree (or the only observer's rating when there is just one)
    if both:
        truth_items = [r for r in both if r["O1"]["rating"] == r["O2"]["rating"]]
        report["truth"] = "consensus of O1 and O2"
        pairs = [(r["O1"]["rating"], min(r.values(), key=lambda x: x["time"])) for r in truth_items]
    elif observers:
        only = observers[0]
        report["truth"] = f"one observer only ({only})"
        pairs = [(r[only]["rating"], r[only]) for r in items.values() if only in r]
    else:
        pairs = []

    # 3. The system's two rules against the ground truth (only moments where the system had an answer)
    for model in MODELS:
        column = f"system_{model}"
        usable = [(truth, row[column]) for truth, row in pairs if row[column]]
        report["models"][model] = scores([t for t, _ in usable], [p for _, p in usable]) if usable else None
    return report
