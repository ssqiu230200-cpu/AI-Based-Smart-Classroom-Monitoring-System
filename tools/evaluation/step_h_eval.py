# ============================================================
# SMART CLASSROOM - Final upgrade Part 4 (Step H): measure "faster and fewer false results"
#
#  10. Temperature scaling: T per model (v3, v4, v4b) chosen on v3's VALIDATION faces (lowest NLL, FER+ labels);
#      ECE (expected calibration error, 15 bins) before / after on the TEST faces, and the v3 + v4b mix.
#   9. Quality gate: test faces made dark / blurry / small (simulated, memory only): how many are skipped and how
#      good my CNN is on the kept and on the skipped faces.
#   8 + 11. Simulated lessons from REAL CNN answers: 25 students, each shows an emotion for a while; every answer is
#      v3 + v4b on one of 6 slightly changed copies (shift, turn, light, noise) of a real FER2013 test face with that
#      FER+ label. The same code as the live system (core/engagement.py) smooths, confirms and raises the alerts.
#      Compared: before (window) / EMA / EMA + temperature / EMA + temperature + confirmation.
#      Measured: label correct, label changes per minute, seconds until a real change is shown, alerts (false =
#      no real low period during the alert), critical captures (false = the student's true emotion was different).
#
#   python tools\evaluation\step_h_eval.py          (about 10 minutes; needs %TEMP%\sc_v4\ferplus_data.npz)
# Output: results\step_h.md + results\step_h.json  (numbers only - no picture is saved)
# ============================================================

import json
import math
import os
import sys
from unittest import mock

import cv2
import numpy as np
from sklearn.metrics import f1_score
from tensorflow.keras.models import load_model

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from models.classifier import EmotionClassifier, compiled, temper
from core.engagement import (EMOTIONS, ENGAGEMENT_MAP, AlertMonitor, class_stats, confirm_step, student_state,
                             update_student)
from core.quality import face_quality
from core.tracker import Track
from tools.datasets.prepare_ferplus import DATA

OUT = "results"
BINS = 15
W3 = config.ENSEMBLE_FRONTAL_WEIGHT_V3                  # straight faces: 0.3 x v3 + 0.7 x v4b
CRITICAL = ("sad", "angry", "fear", "disgust")
LOW = [e for e in EMOTIONS if ENGAGEMENT_MAP[e] == "Low"]
STEP = config.PREDICTION_INTERVAL                       # one CNN answer per student every 0.5 s
LESSON_MINUTES, STUDENTS, LESSONS, VARIANTS = 30, 25, 4, 6


def probabilities(run, faces):
    batch = (faces.astype(np.float32) / 255.0)[..., None]
    return np.concatenate([EmotionClassifier.run(run, batch[i:i + 512], True) for i in range(0, len(batch), 512)])


def ece(prob, truth):
    """Expected calibration error: |confidence - accuracy| per confidence bin, weighted by the bin's share."""
    confidence, correct = prob.max(axis=1), prob.argmax(axis=1) == truth
    edges, total = np.linspace(0, 1, BINS + 1), 0.0
    for low, high in zip(edges[:-1], edges[1:]):
        inside = (confidence > low) & (confidence <= high)
        if inside.any():
            total += inside.mean() * abs(confidence[inside].mean() - correct[inside].mean())
    return round(100 * total, 2)


def nll(prob, truth):
    return float(-np.mean(np.log(np.clip(prob[np.arange(len(truth)), truth], 1e-12, 1))))


def fit_temperature(prob, truth):
    return float(min(np.round(np.arange(0.5, 3.001, 0.01), 2), key=lambda t: nll(temper(prob, t), truth)))


def macro_f1(prob, truth):
    return round(100 * f1_score(truth, prob.argmax(axis=1), average="macro"), 1)


def accuracy(prob, truth):
    return round(100 * float(np.mean(prob.argmax(axis=1) == truth)), 1)


# ---------------- 10. temperature scaling ----------------

def temperature_part(runs, data):
    keep, keep_test = data["val_usable"], data["test_usable"]
    val_x, val_y = data["val_x"][keep], data["val_soft"][keep].argmax(axis=1)
    test_x, test_y = data["test_x"][keep_test], data["test_soft"][keep_test].argmax(axis=1)
    out, raw_test = {"models": {}}, {}
    for name, run in runs.items():
        t = fit_temperature(probabilities(run, val_x), val_y)
        raw_test[name] = p = probabilities(run, test_x)
        out["models"][name] = {"T": t, "ece_before": ece(p, test_y), "ece_after": ece(temper(p, t), test_y),
                               "nll_before": round(nll(p, test_y), 3), "nll_after": round(nll(temper(p, t), test_y), 3)}
        print(f"{name}: T = {t}  ECE {out['models'][name]['ece_before']}% -> {out['models'][name]['ece_after']}%", flush=True)
    t3, t4b = out["models"]["v3"]["T"], out["models"]["v4b"]["T"]
    before = W3 * raw_test["v3"] + (1 - W3) * raw_test["v4b"]
    after = W3 * temper(raw_test["v3"], t3) + (1 - W3) * temper(raw_test["v4b"], t4b)
    out["mix"] = {name: {"ece": ece(p, test_y), "accuracy": accuracy(p, test_y), "macro_f1": macro_f1(p, test_y)}
                  for name, p in (("before", before), ("after", after))}
    print("v3 + v4b mix:", out["mix"], flush=True)
    return out


# ---------------- 9. quality gate ----------------

def conditions(faces):
    """name -> (native-size faces the camera would give, the 48 x 48 faces my CNN sees)."""
    def small(f, s):
        return cv2.resize(f, (s, s), interpolation=cv2.INTER_AREA)
    up = lambda f: cv2.resize(f, (48, 48))
    made = {
        "normal (48 px)": [f for f in faces],
        "far (24 px)": [small(f, 24) for f in faces],
        "far (30 px)": [small(f, 30) for f in faces],
        "dim light (x0.5)": [(f * 0.5).astype(np.uint8) for f in faces],
        "dark (x0.25)": [(f * 0.25).astype(np.uint8) for f in faces],
        "blur (sigma 1.5)": [cv2.GaussianBlur(f, (0, 0), 1.5) for f in faces],
        "strong blur (sigma 2.5)": [cv2.GaussianBlur(f, (0, 0), 2.5) for f in faces],
        "far + blur (24 px, sigma 1)": [cv2.GaussianBlur(small(f, 24), (0, 0), 1.0) for f in faces],
    }
    return {name: (native, np.array([up(f) if f.shape[0] != 48 else f for f in native])) for name, native in made.items()}


def quality_part(runs, data, temperatures):
    keep = data["test_usable"]
    faces, truth = data["test_x"][keep], data["test_soft"][keep].argmax(axis=1)
    rows = []
    for name, (native, seen) in conditions(faces).items():
        reasons = [face_quality(f, (0, 0, f.shape[1], f.shape[0])) for f in native]
        gated = np.array([r is not None for r in reasons])
        p = (W3 * temper(probabilities(runs["v3"], seen), temperatures["v3"])
             + (1 - W3) * temper(probabilities(runs["v4b"], seen), temperatures["v4b"]))
        row = {"condition": name, "skipped_pct": round(100 * gated.mean(), 1),
               "dark": sum(r == "dark" for r in reasons), "blurry": sum(r == "blurry" for r in reasons),
               "f1_all": macro_f1(p, truth), "acc_all": accuracy(p, truth),
               "f1_kept": macro_f1(p[~gated], truth[~gated]) if (~gated).sum() > 50 else None,
               "acc_kept": accuracy(p[~gated], truth[~gated]) if (~gated).sum() > 50 else None,
               "acc_skipped": accuracy(p[gated], truth[gated]) if gated.sum() > 50 else None}
        rows.append(row)
        print("quality:", row, flush=True)
    return {"min_brightness": config.QUALITY_MIN_BRIGHTNESS, "min_sharpness": config.QUALITY_MIN_SHARPNESS,
            "rows": rows}


def sharpness_percentiles(data):
    from core.quality import sharpness
    faces = data["test_x"][data["test_usable"]]
    out = {}
    for name, (native, _) in conditions(faces[:2000]).items():
        values = [sharpness(f) for f in native]
        out[name] = {p: round(float(np.percentile(values, p)), 3) for p in (2, 5, 25, 50)}
    return out


# ---------------- 8 + 11. simulated lessons ----------------

def jitter(face, rng):
    """A slightly changed copy of the same face: as the next camera frame of the same student."""
    angle, dx, dy = rng.uniform(-6, 6), rng.integers(-2, 3), rng.integers(-2, 3)
    move = cv2.getRotationMatrix2D((24, 24), angle, 1.0)
    move[:, 2] += (dx, dy)
    out = cv2.warpAffine(face, move, (48, 48), borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    out = out * rng.uniform(0.85, 1.15) + rng.normal(0, 3, out.shape)
    return np.clip(out, 0, 255).astype(np.uint8)


def answer_pool(runs, data, rng, faces_per_emotion=220):
    """Per emotion: real test faces with that FER+ label, each with VARIANTS changed copies -> raw v3 / v4b answers."""
    keep = np.where(data["test_usable"])[0]
    label = data["test_soft"].argmax(axis=1)
    pool = {}
    for index, emotion in enumerate(EMOTIONS):
        chosen = [i for i in keep if label[i] == index]
        chosen = list(rng.choice(chosen, min(faces_per_emotion, len(chosen)), replace=False))
        copies = np.array([jitter(data["test_x"][i], rng) for i in chosen for _ in range(VARIANTS)])
        pool[emotion] = {name: probabilities(run, copies).reshape(len(chosen), VARIANTS, -1)
                         for name, run in runs.items() if name in ("v3", "v4b")}
        print(f"pool {emotion}: {len(chosen)} faces", flush=True)
    return pool


def lesson_script(rng):
    """True emotions per student per step. Mood changes every 4 minutes: lively (12% low) / dull (40% low)."""
    steps = int(LESSON_MINUTES * 60 / STEP)
    lively_emotions = ["happy", "surprise", "neutral", "neutral", "neutral"]
    script = np.empty((STUDENTS, steps), dtype=object)
    faces = np.zeros((STUDENTS, steps), dtype=int)
    for s in range(STUDENTS):
        t = 0
        while t < steps:
            dull = (t * STEP // 240) % 2 == 1
            low_chance = 0.40 if dull else 0.12
            # low emotions: angry 20%, disgust 5%, fear 25%, sad 50% (LOW is in label order: angry, disgust, fear, sad)
            emotion = rng.choice(LOW, p=[0.2, 0.05, 0.25, 0.5]) if rng.random() < low_chance else rng.choice(lively_emotions)
            length = max(10, int(rng.exponential(45) / STEP))
            script[s, t:t + length] = emotion
            faces[s, t:t + length] = rng.integers(0, 10 ** 6)
            t += length
    return script, faces


VARIANTS_H = {
    "before (window)": dict(SMOOTHING="window", TEMPERATURE_SCALING=False, CONFIRM_GATE=False),
    "EMA 2 s": dict(SMOOTHING="ema", TEMPERATURE_SCALING=False, CONFIRM_GATE=False),
    "EMA + temperature": dict(SMOOTHING="ema", TEMPERATURE_SCALING=True, CONFIRM_GATE=False),
    "EMA + temperature + confirmation": dict(SMOOTHING="ema", TEMPERATURE_SCALING=True, CONFIRM_GATE=True),
}


def run_lesson(script, faces, pool, temperatures, settings, rng):
    switches = dict(settings, QUALITY_GATE=False, FAR_FACE_EMOTION=False, HEAD_POSE=False, ENGAGEMENT_MODEL="emotion_only")
    with mock.patch.multiple(config, **switches):
        t3 = temperatures["v3"] if settings["TEMPERATURE_SCALING"] else 1.0
        t4b = temperatures["v4b"] if settings["TEMPERATURE_SCALING"] else 1.0
        tracks = [Track(s + 1, (0, 0, 100, 100)) for s in range(STUDENTS)]
        monitor, truth_monitor = AlertMonitor(), AlertMonitor()
        steps = script.shape[1]
        correct_emotion = correct_level = changes = 0
        shown_level = [None] * STUDENTS
        delays, waiting = [], {}
        streaks, captured, captures = {}, set(), []
        truth_above = []
        for step in range(steps):
            now = step * STEP
            states = []
            for s, track in enumerate(tracks):
                emotion = script[s, step]
                face = faces[s, step] % len(pool[emotion]["v3"])
                variant = rng.integers(VARIANTS)
                p3 = temper(pool[emotion]["v3"][face, variant][None], t3)[0]
                p4b = temper(pool[emotion]["v4b"][face, variant][None], t4b)[0]
                mixed = W3 * p3 + (1 - W3) * p4b
                if config.CONFIRM_GATE:
                    confirm_step(track, now, p3, p4b, mixed)
                state = update_student(track, mixed, now=now)
                states.append(state)
                true_level = ENGAGEMENT_MAP[emotion]
                correct_emotion += state["emotion"] == emotion
                correct_level += state["level"] == true_level
                if shown_level[s] is not None and state["level"] != shown_level[s]:
                    changes += 1
                shown_level[s] = state["level"]
                # reaction time: a real level change -> seconds until it is shown (at most 20 s)
                if step and ENGAGEMENT_MAP[script[s, step - 1]] != true_level:
                    waiting[s] = (now, true_level)
                if s in waiting:
                    since, wanted = waiting[s]
                    if state["level"] == wanted or now - since >= 20:
                        delays.append(now - since)
                        del waiting[s]
                # critical capture (same rule as core/capture.py: own emotion, confidence, 10 s, once per emotion)
                critical = state["emotion"] in CRITICAL and state["confidence"] / 100 >= config.CAPTURE_MIN_CONFIDENCE
                if not critical:
                    streaks.pop(s, None)
                    continue
                if streaks.get(s, (None,))[0] != state["emotion"]:
                    streaks[s] = (state["emotion"], now)
                ready = now - streaks[s][1] >= config.CAPTURE_MIN_SECONDS and (s, state["emotion"]) not in captured
                if ready and (not config.CONFIRM_GATE or state.get("confirmed_emotion") == state["emotion"]):
                    captured.add((s, state["emotion"]))
                    captures.append(state["emotion"] != emotion)
            if step % int(1 / STEP) == 0:              # class numbers + alert once per second, as live
                monitor.update(now, class_stats(states))
                true_low = sum(ENGAGEMENT_MAP[e] == "Low" for e in script[:, step])
                true_stats = {"total": STUDENTS, "low_share_pct": 100 * true_low / STUDENTS,
                              "not_participating": true_low, "low_emotion_counts": {}}
                truth_monitor.update(now, true_stats)
                if true_stats["low_share_pct"] > monitor.threshold:
                    truth_above.append(now)
    end = steps * STEP
    truth_above = np.array(truth_above)

    def had_real_low(alert):
        stop = alert.ended_at if alert.ended_at is not None else end
        return bool(((truth_above >= alert.started_at) & (truth_above <= stop)).any())

    def overlaps(a, b):
        return a.started_at <= (b.ended_at or end) and b.started_at <= (a.ended_at or end)

    alerts = monitor.alerts
    return {"answers": STUDENTS * steps, "correct_emotion": correct_emotion, "correct_level": correct_level,
            "level_changes": changes, "minutes": LESSON_MINUTES, "delays": delays,
            "alerts": len(alerts), "false_alerts": sum(not had_real_low(a) for a in alerts),
            "real_alerts": len(truth_monitor.alerts),
            "missed_alerts": sum(not any(overlaps(r, a) for a in alerts) for r in truth_monitor.alerts),
            "captures": len(captures), "false_captures": sum(captures)}


def lessons_part(runs, data, temperatures):
    pool = answer_pool(runs, data, np.random.default_rng(11))
    results = {}
    for name, settings in VARIANTS_H.items():
        total = {}
        for lesson in range(LESSONS):
            script, faces = lesson_script(np.random.default_rng(100 + lesson))     # the same lessons for every variant
            one = run_lesson(script, faces, pool, temperatures, settings, np.random.default_rng(200 + lesson))
            for key, value in one.items():
                total[key] = total.get(key, [] if key == "delays" else 0) + value
        delays = total.pop("delays")
        minutes = total["minutes"]
        results[name] = {
            "emotion_correct_pct": round(100 * total["correct_emotion"] / total["answers"], 1),
            "level_correct_pct": round(100 * total["correct_level"] / total["answers"], 1),
            "level_changes_per_student_minute": round(total["level_changes"] / (STUDENTS * minutes), 2),
            "reaction_seconds_mean": round(float(np.mean(delays)), 1),
            "alerts": total["alerts"], "false_alerts": total["false_alerts"],
            "real_alerts": total["real_alerts"], "missed_alerts": total["missed_alerts"],
            "captures": total["captures"], "false_captures": total["false_captures"],
            "false_capture_rate_pct": round(100 * total["false_captures"] / total["captures"], 1) if total["captures"] else None,
        }
        print(name, results[name], flush=True)
    return results


def capture_limit_part(runs, data, temperatures, before_captures):
    """Temperature scaling makes the models surer, so more answers pass the capture limit. Which limit gives about
    as many captures as before (window, no temperature)? The lowest one with no more captures than before."""
    pool = answer_pool(runs, data, np.random.default_rng(11))
    rows = []
    for limit in (0.60, 0.65, 0.70, 0.75, 0.80):
        captures = false = 0
        with mock.patch.object(config, "CAPTURE_MIN_CONFIDENCE", limit):
            for lesson in range(LESSONS):
                script, faces = lesson_script(np.random.default_rng(100 + lesson))
                one = run_lesson(script, faces, pool, temperatures, VARIANTS_H["EMA + temperature"],
                                 np.random.default_rng(200 + lesson))
                captures, false = captures + one["captures"], false + one["false_captures"]
        rows.append({"limit": limit, "captures": captures, "false_captures": false,
                     "false_capture_rate_pct": round(100 * false / captures, 1) if captures else None})
        print("capture limit:", rows[-1], flush=True)
    fitting = [r for r in rows if r["captures"] <= before_captures]
    chosen = min(fitting, key=lambda r: r["limit"]) if fitting else rows[-1]
    return {"before_captures": before_captures, "rows": rows, "chosen": chosen["limit"]}


def main():
    with np.load(DATA) as stored:
        data = {key: stored[key] for key in stored.files}      # read every array ONCE (npz reads again on every use)
    runs = {name: compiled(load_model(os.path.join(config.MODELS_DIR, config.MODEL_FILES[name]), compile=False))
            for name in ("v3", "v4", "v4b")}
    again = [a.split("=", 1)[1].split(",") for a in sys.argv if a.startswith("--again=")]
    if again:                                        # e.g. --again=quality,lessons: measure only these parts again
        with open(os.path.join(OUT, "step_h.json")) as f:
            report = json.load(f)
        temperatures = {name: m["T"] for name, m in report["temperature"]["models"].items()}
        if "quality" in again[0]:
            report["sharpness_percentiles"] = sharpness_percentiles(data)
            report["quality"] = quality_part(runs, data, temperatures)
        if "lessons" in again[0]:
            report["lessons"] = lessons_part(runs, data, temperatures)
            report["setup"].update(confirm_min_confidence=config.CONFIRM_MIN_CONFIDENCE,
                                   confirm_seconds=config.CONFIRM_SECONDS, ema_seconds=config.EMA_SECONDS)
        if "capture" in again[0]:
            report["capture_limit"] = capture_limit_part(runs, data, temperatures,
                                                         report["lessons"]["before (window)"]["captures"])
        with open(os.path.join(OUT, "step_h.json"), "w") as f:
            json.dump(report, f, indent=2)
        write_markdown(report)
        print("Done. results\\step_h.md (measured again:", ", ".join(again[0]) + ")")
        return
    report = {"temperature": temperature_part(runs, data)}
    temperatures = {name: m["T"] for name, m in report["temperature"]["models"].items()}
    report["sharpness_percentiles"] = sharpness_percentiles(data)
    print("sharpness percentiles:", report["sharpness_percentiles"], flush=True)
    report["quality"] = quality_part(runs, data, temperatures)
    report["lessons"] = lessons_part(runs, data, temperatures)
    report["capture_limit"] = capture_limit_part(runs, data, temperatures, report["lessons"]["before (window)"]["captures"])
    report["setup"] = {"lessons": LESSONS, "minutes": LESSON_MINUTES, "students": STUDENTS, "answer_every_s": STEP,
                       "alert_threshold": config.ALERT_THRESHOLD, "alert_trigger_s": config.ALERT_TRIGGER_SECONDS,
                       "confirm_min_confidence": config.CONFIRM_MIN_CONFIDENCE, "confirm_seconds": config.CONFIRM_SECONDS,
                       "ema_seconds": config.EMA_SECONDS, "capture_min_confidence": config.CAPTURE_MIN_CONFIDENCE,
                       "capture_min_seconds": config.CAPTURE_MIN_SECONDS}
    with open(os.path.join(OUT, "step_h.json"), "w") as f:
        json.dump(report, f, indent=2)
    write_markdown(report)
    print("Done. results\\step_h.md")


def write_markdown(r):
    t, q, les, setup = r["temperature"], r["quality"], r["lessons"], r["setup"]
    lines = ["# Step H – faster and fewer false results (final upgrade, Part 4)", "",
             "Made by `tools/evaluation/step_h_eval.py`. FER2013 test faces with FER+ labels (public data, memory only). "
             "No picture was saved.", "",
             "## 10. Temperature scaling (T chosen on validation faces, measured on test faces)", "",
             "| Model | T | ECE before | ECE after | NLL before | NLL after |", "|---|---|---|---|---|---|"]
    for name, m in t["models"].items():
        lines.append(f"| {name} | {m['T']} | {m['ece_before']}% | {m['ece_after']}% | {m['nll_before']} | {m['nll_after']} |")
    mb, ma = t["mix"]["before"], t["mix"]["after"]
    lines += ["", f"v3 + v4b mix (straight faces, {W3} × v3): ECE {mb['ece']}% → **{ma['ece']}%**, accuracy "
              f"{mb['accuracy']}% → {ma['accuracy']}%, macro-F1 {mb['macro_f1']}% → {ma['macro_f1']}%. "
              "ECE = how far the confidence is from the real share of correct answers (0% = honest).", "",
              f"## 9. Quality gate (brightness under {q['min_brightness']} or sharpness under {q['min_sharpness']} "
              "→ no emotion, the head still counts)", "",
              "| Condition (simulated) | Skipped | Accuracy all | Accuracy kept | Accuracy skipped | macro-F1 all | macro-F1 kept |",
              "|---|---|---|---|---|---|---|"]
    fmt = lambda v: "–" if v is None else f"{v}%"
    for row in q["rows"]:
        lines.append(f"| {row['condition']} | {row['skipped_pct']}% | {fmt(row['acc_all'])} | {fmt(row['acc_kept'])} | "
                     f"{fmt(row['acc_skipped'])} | {fmt(row['f1_all'])} | {fmt(row['f1_kept'])} |")
    lines += ["", "## 8 + 11. Simulated lessons (real CNN answers, same code as the live system)", "",
              f"{setup['lessons']} lessons × {setup['minutes']} min × {setup['students']} students, one answer per student "
              f"every {setup['answer_every_s']} s (v3 + v4b on one of {VARIANTS} slightly changed copies of a real test face "
              f"with the true FER+ emotion). Alert: low share above {setup['alert_threshold']}% for "
              f"{setup['alert_trigger_s']} s. Capture: critical emotion with confidence ≥ {setup['capture_min_confidence']} "
              f"for {setup['capture_min_seconds']} s. Confirmation: v3 and v4b agree, confidence ≥ "
              f"{setup['confirm_min_confidence']}, for {setup['confirm_seconds']} s.", "",
              "| | Emotion correct | Level correct | Level changes / student / min | Reaction (s) | Alerts (false) | "
              "Missed real alerts | Captures (false) | False capture rate |", "|---|---|---|---|---|---|---|---|---|"]
    for name, x in les.items():
        lines.append(f"| {name} | {x['emotion_correct_pct']}% | {x['level_correct_pct']}% | "
                     f"{x['level_changes_per_student_minute']} | {x['reaction_seconds_mean']} | {x['alerts']} ({x['false_alerts']}) | "
                     f"{x['missed_alerts']} of {x['real_alerts']} | {x['captures']} ({x['false_captures']}) | "
                     f"{fmt(x['false_capture_rate_pct'])} |")
    before, gated = les["before (window)"], les["EMA + temperature + confirmation"]
    lines += ["", f"**The confirmation rule (11) removed {before['alerts'] - gated['alerts']} of {before['alerts']} alerts** "
              f"but missed {gated['missed_alerts']} of {gated['real_alerts']} real low periods, and the false capture rate "
              f"did not go down ({les['EMA + temperature']['false_capture_rate_pct']}% → {gated['false_capture_rate_pct']}%): "
              "v3 and v4b mostly make the SAME mistakes (v4b was trained from v3's line), so their agreement does not "
              "filter wrong answers - it only removes uncertain right ones. **Decision (student): the rule stays OFF** "
              "(`CONFIRM_GATE = False`); EMA and temperature scaling stay on."]
    cap = r.get("capture_limit")
    if cap:
        lines += ["", "### Capture limit with temperature scaling", "",
                  f"Temperature scaling makes the models surer, so more answers pass the capture limit. Before Step H: "
                  f"{cap['before_captures']} captures. EMA + temperature with a stricter limit:", "",
                  "| Capture limit | Captures | False | False capture rate |", "|---|---|---|---|"]
        lines += [f"| {x['limit']:.2f} | {x['captures']} | {x['false_captures']} | {fmt(x['false_capture_rate_pct'])} |"
                  for x in cap["rows"]]
        lines += ["", f"Chosen: **CAPTURE_MIN_CONFIDENCE = {cap['chosen']:.2f}** (the lowest limit with no more "
                  "captures than before)."]
    lines += ["",
              "Limits: the lessons and the dark / blurry / small faces are simulations made from FER2013 test pictures; "
              "real students move, talk and are seen from other angles. The real false capture rate comes from the "
              "lecturers' Yes / No answers (Head of Department page, Chapter 4)."]
    with open(os.path.join(OUT, "step_h.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
