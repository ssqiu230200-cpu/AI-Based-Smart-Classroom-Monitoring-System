<div align="center">

# AI-Based Smart Classroom Monitoring System

### Camera-based emotion detection and student engagement analytics, with privacy by design

<img src="docs/screenshots/live_monitor.png" alt="Live Monitor dashboard with a simulated classroom" width="100%">

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![TensorFlow](https://img.shields.io/badge/TensorFlow-2.21-FF6F00?logo=tensorflow&logoColor=white)
![OpenCV](https://img.shields.io/badge/OpenCV-5.0-5C3EE8?logo=opencv&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.1-000000?logo=flask&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-WAL-003B57?logo=sqlite&logoColor=white)
![Tests](https://img.shields.io/badge/automated%20tests-1000%2B-2ea44f)
![Languages](https://img.shields.io/badge/UI-English%20%C2%B7%20Kurdish%20(RTL)%20%C2%B7%20Malay-7B61FF)
![Privacy](https://img.shields.io/badge/privacy-no%20images%20stored-0D7F6A)
![Licence](https://img.shields.io/badge/licence-all%20rights%20reserved-lightgrey)

**Final Year Project · Bachelor of Information Technology (Hons.) · Sarya Shwan Mhammad**

</div>

---

## Table of contents

1. [Overview](#overview)
2. [Main features](#main-features)
3. [Screenshots](#screenshots)
4. [System architecture](#system-architecture)
5. [Custom CNN models and ensemble](#custom-cnn-models-and-ensemble)
6. [Verified evaluation results](#verified-evaluation-results)
7. [Database reliability](#database-reliability)
8. [Privacy by design](#privacy-by-design)
9. [Technology stack](#technology-stack)
10. [Installation and setup](#installation-and-setup)
11. [Project structure](#project-structure)
12. [Testing](#testing)
13. [Known limitations](#known-limitations)
14. [Roadmap](#roadmap)
15. [Author](#author)
16. [Licence and acknowledgements](#licence-and-acknowledgements)

---

## Overview

A camera in a physical classroom watches the students' faces. **Convolutional neural networks that I designed and
trained myself** classify every visible face into one of seven facial expressions (angry, disgust, fear, happy,
neutral, sad, surprise). The expressions are turned into **class-level engagement** (High / Medium / Low), which a
teacher dashboard shows live, second by second, together with charts, alerts and practical teaching tips.

The system was built around one rule: **students are never identified and no images are kept.** Camera frames are
processed in memory and discarded right after classification; students appear only as anonymous, per-lesson IDs
(S01, S02 …); the database stores numbers only.

**Project objectives**

1. Detect students' facial expressions with AI techniques.
2. Give teachers real-time engagement information about the whole class.
3. Provide a teacher dashboard for monitoring the classroom.
4. Warn automatically when engagement stays low.
5. Protect student privacy: no personal or biometric data stored.

---

## Main features

| Area | What the system does |
|---|---|
| **Live Monitor** | Live camera view with an engagement-coloured box and label per face (`S03 · Sad`), 5 KPI cards (students detected, participating, class engagement, low-engagement share, most common expression), anonymous student list, charts for the last minutes, expression distribution. Updates every second. |
| **Automatic alerts** | An alert starts when the share of low-engagement faces stays above a threshold (default 25 %) for a chosen time, and resolves when it drops again. Alert history with duration and main expression. |
| **Teaching support** | An offline, rule-based *Class engagement advisor* and *AI Coach* suggest short actions (a question, a short break, a change of activity) from whole-class numbers only, never about one student. Feedback buttons record what helped. |
| **Records and reports** | Lesson reports per session, weekly overviews per class, CSV export and print views. |
| **Teacher and Head of Department dashboards** | Role-based access: *Teacher* (own lessons), *Administrator / Head of Department* (all teachers, classes, department week, system health, user management), *Viewer* (read-only). |
| **AI Model page** | Five verified summary cards, the Model Playground (real model on FER2013 test faces, only on request), and a Model Intelligence section with three tabs: per-emotion performance (F1, precision, recall, main confusions, one limitation), previous vs current model with regressions listed, and classroom conditions (camera, light, face size, head direction, speed) with the model and date of every measurement. How the AI works, model history, training datasets and all full evaluation tables are in collapsed sections. |
| **System Health** | CPU, RAM, camera FPS and processing time, a central diagnostics source with possible causes and safe actions, an AI Model Supervisor (model agreement, low-confidence share). |
| **Camera Setup Assistant** | Checks light, blur, face size and frame rate before a lesson. |
| **Three languages** | English, Kurdish Sorani (full right-to-left layout) and Malay. |
| **Security** | bcrypt password hashing, random first-run passwords, session timeout, sign-in lock-out after repeated failures, essential cookies only, login log. |
| **Optional lecturer review** *(off by default)* | Only when the Head of Department enables it with written consent: short, **encrypted** face crops of critical moments for the lecturer to confirm or reject, **automatically deleted within 7 days**. |

---

## Screenshots

All screenshots were taken from a fresh database with the **simulated classroom** (drawn silhouettes). They contain
no real faces, names or lessons.

| Live Monitor | AI Model & Dataset |
|---|---|
| <img src="docs/screenshots/live_monitor_full.png" alt="Live Monitor with KPI cards, AI Coach and student list"> | <img src="docs/screenshots/ai_model.png" alt="AI Model page with verified summary cards"> |
| **System Health** | **Kurdish (right-to-left) interface** |
| <img src="docs/screenshots/system_health.png" alt="System Health page"> | <img src="docs/screenshots/live_monitor_kurdish.png" alt="Live Monitor in Kurdish Sorani, right-to-left"> |
| **Sign-in** | |
| <img src="docs/screenshots/login.png" alt="Sign-in page"> | |

---

## System architecture

```mermaid
flowchart LR
    subgraph Classroom
        CAM[USB / laptop camera]
    end

    subgraph Engine["Camera engine (background thread, memory only)"]
        DET["Face detection<br/>YuNet (+ tiles for far faces)"]
        TRK["Anonymous tracking<br/>S01, S02 … per lesson"]
        QG["Quality gate<br/>blur / dark / too small"]
        CNN["CNN ensemble<br/>v3 + v6b, 48×48 grey"]
        SM["Smoothing<br/>EMA ≈ 2 s per student"]
        ENG["Engagement<br/>High · Medium · Low"]
        CLK["Per-second schedule<br/>+ quality labels"]
    end

    subgraph Storage
        Q[("Bounded write queue<br/>batches · retries")]
        DB[("SQLite (WAL)<br/>numbers only")]
    end

    subgraph Web["Flask web application"]
        API["/api/live · /video_feed (MJPEG)"]
        UI["Dashboards<br/>Teacher · Head of Department"]
        ALR["Alerts · Advisor · Reports"]
    end

    CAM --> DET --> TRK --> QG --> CNN --> SM --> ENG --> CLK --> Q --> DB
    ENG --> API --> UI
    DB --> ALR --> UI
    CNN -. "frame discarded after classification" .-> BIN(["no image stored"])
```

**Engagement rules**

| Facial expression | Engagement level |
|---|---|
| happy, surprise | High |
| neutral | Medium |
| sad, angry, fear, disgust | Low |

- *Participating* = High or Medium.
- *Class engagement %* = (High × 1 + Medium × 0.5) / faces × 100.
- *Low-engagement share %* = Low / faces × 100. This drives the alert.

---

## Custom CNN models and ensemble

All networks are my own architectures, trained from scratch or fine-tuned in this project (`train_model*.py`).

| Model | Architecture | Training data | Role |
|---|---|---|---|
| **v3** | Custom CNN: Conv + BatchNorm + MaxPool + Dropout blocks, Dense, softmax · **1,209,831 parameters** | FER2013 (48×48 greyscale, augmentation: flip, rotate, zoom) | Base model, always part of the ensemble |
| **v6b** | v4b CNN + Squeeze-and-Excitation attention block + wider dense layer · **1,252,599 parameters** | Fine-tuned on FER+ labels, RAF-DB and KDEF incl. 90° side faces (KDEF split by person) | Partner model |
| Earlier versions | Baseline, v2, v4, v4b, v4c, v5, v6-arch | Kept for comparison; failed experiments are documented in the app's model history | History |

```mermaid
flowchart LR
    F["Face crop<br/>48×48 grey, 0–1<br/>+ mirrored copy"] --> V3["v3 CNN"]
    F --> V6["v6b CNN"]
    V3 --> T3["Temperature scaling<br/>T = 0.89"]
    V6 --> T6["Temperature scaling<br/>T = 0.68"]
    T3 --> W{"Head-pose weighting<br/>v3: 0.2 frontal · 0.0 turned"}
    T6 --> W
    W --> B["Per-expression bias<br/>(tuned on validation only)"]
    B --> P["7 calibrated probabilities"]
```

- **Mirror averaging:** each face is classified as itself and mirrored, and the answers are averaged.
- **Temperature scaling:** makes each model's confidence better calibrated before mixing.
- **Head-pose weighting:** uses the head turn estimated from YuNet's five landmarks.
- **Per-expression bias:** a logit adjustment tuned on validation faces only.

---

## Verified evaluation results

Every number below comes from the project's own evaluation files (`results/*.json`). Test images were never used for
training or tuning (partition level). The tables use the **original published splits**; the image-level overlap check
below shows how much the numbers change when test images that also appear in the training data are removed.

**Deployed ensemble v3 + v6b, accuracy / macro-F1 (%)**

| Test set | Faces | v3 alone | Previous mix v3 + v4b | **Deployed v3 + v6b** |
|---|---:|---:|---:|---:|
| FER+ test (FER2013 test images, FER+ labels) | 7,016 | 69.0 / 60.1 | 80.0 / 70.6 | **80.8 / 70.5** |
| RAF-DB test (real-world photos) | 3,068 | 62.5 / 46.6 | 66.6 / 44.4 | **74.6 / 66.5** |
| KDEF 0° (14 unseen people) | 196 | 68.4 / 68.2 | 56.6 / 52.9 | **84.7 / 84.6** |
| KDEF 45° | 390 | 48.2 / 45.6 | 39.2 / 32.2 | **81.8 / 81.5** |
| KDEF 90° (full side faces) | 390 | not measured | not measured | **55.1 / 52.1** |

**Per-expression F1 of the deployed ensemble on the FER+ test set (%)**

| Angry | Disgust | Fear | Happy | Neutral | Sad | Surprise |
|---:|---:|---:|---:|---:|---:|---:|
| 76.6 | 51.0 | 52.9 | 91.3 | 82.8 | 54.9 | 84.1 |

**Train/test overlap check (deployed v3 + v6b, frozen, nothing re-tuned)**

Test images that are exact copies (identical pixels) or near copies (dHash Hamming distance ≤ 6 and pixel correlation
≥ 0.95) of training images were found and removed, and the same frozen model was scored again
(`results/overlap/`). FER2013: 568 exact + 192 near copies + 4 mirrored; RAF-DB: 40 near copies.

| Test set | Faces | Accuracy | Macro-F1 | ECE (15 bins) |
|---|---:|---:|---:|---:|
| FER+ test, original split | 7,016 | 80.8 | 70.5 | 4.42 |
| FER+ test, exact copies removed | 6,459 | 80.5 | 68.5 | 4.06 |
| FER+ test, exact + near copies removed | 6,269 | 80.6 | 67.5 | 4.10 |
| RAF-DB test, original split | 3,068 | 74.6 | 66.5 | 2.92 |
| RAF-DB test, near copies removed | 3,028 | 74.8 | 66.5 | 3.03 |

Accuracy hardly changes; FER+ macro-F1 drops by 3 points, mainly through disgust (F1 51.0 → 40.8), fear (52.9 → 48.9)
and surprise (84.1 → 80.1).

**Other measurements**

| Measurement | Result |
|---|---|
| v3 alone, FER2013 original labels (7,178 test images) | 66.9 % accuracy, 64.9 % macro-F1 |
| Face detection on 300 test faces, normal light | YuNet 98.3 % · Haar Cascade 61.3 % |
| Live engine, 25 faces, laptop CPU only (Intel Core i5-8210Y, 2 cores, 8 GB, no GPU) | 6.1 FPS, 197 ms delay (benchmark) · 6.2 FPS (latest run) |
| Calibration | Temperature scaling per model; ECE reported in the app |

> **What these results do not prove.** Benchmark accuracy on public datasets is not proof of accuracy in a real
> classroom. A dataset label is an annotation of a facial expression, not proof of how a person felt. Model
> agreement and confidence are not correctness.

---

## Database reliability

The database layer was hardened in a dedicated reliability phase. Before/after numbers were measured on the same
laptop with the same workload.

| Improvement | Result |
|---|---|
| WAL journal, foreign keys, busy timeout, `secure_delete` | Deleted data is overwritten; the write-ahead log is truncated after deletions |
| Versioned schema migrations (v1 → v3) with tested rollback and automatic photo-free safety copy | All historical records preserved and verified after the upgrade |
| Fixed per-second observation schedule | Recording completeness **87–96 % → 100 %** (1–25 faces); timer drift no longer accumulates |
| Background database writer (bounded queue, batching, retries, pending-writes file) | Camera-loop blocking **≈ 86–90 ms → 0.05 ms** per second |
| Quality labels and gap reasons | No-data seconds are never counted as 0 % engagement |
| Session reliability | One lesson at a time, owner-only control, single dashboard instance lock, interrupted lessons recovered |
| 60-minute controlled run | 3,602 / 3,602 seconds recorded, 0 duplicates, 0 failed writes |

---

## Privacy by design

- **Memory only:** camera frames are processed in memory and discarded after classification. The live view is
  streamed as MJPEG from memory and never written to disk.
- **Anonymous IDs:** students are tracked by position, not identity. There is no face recognition, the IDs reset
  every lesson, and no names are kept.
- **Numbers only:** the database stores times, percentages, counts, settings and hashed passwords.
- **Student notice first:** before the first camera lesson the teacher must confirm that the students were informed.
- **Optional lecturer review is off by default:**
  - It needs department consent.
  - Photos are encrypted (Fernet: AES + HMAC) and deleted within 7 days.
  - Every view is logged.
  - Backups are always made without photos.
- **Optional online AI:** the AI text for advice and summaries is off unless an API key is configured. Only numbers
  are sent, never images, names or IDs. The offline rule-based advisor is always the fallback.

---

## Technology stack

| Layer | Technologies |
|---|---|
| AI / computer vision | Python 3.11, TensorFlow / Keras 2.21, OpenCV 5.0 (YuNet, Haar Cascade), NumPy, scikit-learn |
| Web application | Flask 3.1, Jinja2 templates, vanilla JavaScript, SVG/CSS charts, CSS (purple-and-gold theme, RTL support) |
| Data | SQLite (WAL), versioned migrations, background writer |
| Security | bcrypt, Flask sessions, Fernet encryption (`cryptography`) |
| Tooling | `unittest` (1,000+ tests), psutil benchmarks, headless-browser screenshots |

---

## Installation and setup

### System requirements

- **OS:** Windows 10/11 (developed and tested on Windows).
- **Python:** 3.11.
- **Hardware:** developed on a 2-core Intel Core i5-8210Y laptop with 8 GB RAM, without a GPU. A webcam is needed
  for live mode.

### 1. Clone and install

```bat
git clone https://github.com/ssqiu230200-cpu/AI-Based-Smart-Classroom-Monitoring-System.git
cd AI-Based-Smart-Classroom-Monitoring-System
py -3.11 -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Files that are not in this repository (and why)

| File | Why it is excluded | How to get it |
|---|---|---|
| Trained models `models/emotion_model_*_best.keras` | v6b and other fine-tuned models were trained on RAF-DB and KDEF, which are licensed for non-commercial research only | Train them with the scripts in `training/` (run from the project folder): `train_model.py` → `train_model_v2.py` → `train_model_v3.py`, then `train_model_v4.py` → `train_model_v4b.py` → `train_model_v4c.py` → `train_model_v6arch.py` → `train_model_v6b.py`. Without the partner model the app runs **v3 alone**. |
| `face_detection_yunet.onnx` | Third-party model | Download `face_detection_yunet_2023mar.onnx` from the [OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) and save it as `models/face_detection_yunet.onnx`. Or set `FACE_DETECTOR = "haar"` in `config.py`. |
| Datasets | Licence terms (no redistribution) | FER2013 → `dataset/FER2013/train|test/<emotion>/`; FER+ labels → `dataset/FERPlus/fer2013new.csv`; RAF-DB and KDEF only with your own academic access |
| Database, backups, `.env`, `instance/` | Private data and secrets | Created automatically on first start |

### 3. First start

```bat
venv\Scripts\activate
python app.py
```

- The first start creates two accounts (Teacher, and Administrator / Head of Department) with **random passwords that
  are printed once in the console**. Write them down and change them after signing in (*Settings & Help → Account*).
- Optionally, set your own first passwords beforehand with the environment variables
  `SMART_CLASSROOM_TEACHER_PASSWORD` and `SMART_CLASSROOM_ADMIN_PASSWORD`.
- Open <http://localhost:5000>. `scripts\start_camera.bat` does the same with a double-click.

### 4. Demo mode (no camera, no model)

Set `DEMO_MODE = True` in `config.py`, then run `python app.py --demo` (or `scripts\start_demo.bat`).

- 24 simulated students.
- Its own separate database.
- Every page is marked as simulated data.

---

## Project structure

See `FOLDER_MAP.md` (every moved file) and `CODE_TOUR.md` (a guided tour of the code).

```
app.py                 Flask routes, login, API, MJPEG video feed
config.py              all settings in one place
core/                  detector, classifier (ensemble), tracker, engagement, engine, demo, advisor, coach
web/                   database, migrations, background writer, model intelligence, health, templates, static files
translations/          English, Kurdish Sorani, Malay
models/                trained models + face detectors + labels.json (models are not in this repository)
training/              CNN training and evaluation scripts (baseline → v6b)
data/                  SQLite databases (created on first start, never shared)
tools/                 benchmarks, evaluation, dataset preparation, screenshots, database tools
scripts/               double-click launchers (.bat)
tests/                 automated tests (unittest)
results/               evaluation numbers read by the AI Model page
docs/screenshots/      README screenshots (simulated data only)
archive/               early prototypes, kept for the history
```

---

## Testing

```bat
venv\Scripts\activate
python -m unittest discover tests
```

The full suite has **1,000+ tests**. They cover:
- engagement maths, alert timing, tracking, sessions and recovery;
- database migrations and rollback, the background writer and privacy rules;
- login, roles, all pages in three languages, and the AI Model numbers.

Tests use temporary databases only. Tests that need the trained models or datasets are skipped when those files are
missing.

---

## Known limitations

- **Benchmarks are not classroom accuracy:** the evaluation uses public datasets; accuracy in a real classroom has not
  yet been measured at scale.
- **Weaker expressions:** disgust, fear and sad are the weakest (F1 51–55 % on FER+). Full side faces (90°) reach
  55 % accuracy, and faces turned more than 60° are shown as uncertain.
- **Expression is not feeling:** the system reads facial expression, not inner feeling or learning.
- **Hardware:** about 6 FPS with 25 faces on a 2-core laptop CPU. Very small or distant faces are counted, but their
  expression is less reliable.
- **Tested setup:** developed and tested on Windows with one camera.
- **Train/test overlap:** the published FER2013 split contains test images that also appear (exactly or nearly) in the
  training data. Removing them changes FER+ accuracy from 80.8 % to 80.6 % and macro-F1 from 70.5 % to 67.5 %
  (see the overlap table above). The main numbers are reported on the original split.
- **Playground pictures:** the Model Playground shows FER2013 test images on the local computer only; they are research
  data and are not part of this repository.
- **Translations:** the Kurdish and Malay translations still need a native-speaker review.

---

## Roadmap

- [x] Model Playground on the AI Model page (balanced and random test samples, per-model agreement, controlled
      stress tests)
- [x] Model intelligence tabs: per-expression performance, classroom suitability, version comparisons
- [x] Image-level duplicate / overlap analysis of the evaluation sets
- [ ] Larger real-classroom validation study with observer ratings
- [ ] Multi-camera support for large lecture halls
- [ ] Native-speaker review of the Kurdish and Malay interface

---

## Author

**Sarya Shwan Mhammad**
- **Programme:** Bachelor of Information Technology (Hons.), Final Year Project.
- **Email:** ssqiu230200@uniq.edu.iq

---

## Licence and acknowledgements

**Copyright © 2026 Sarya Shwan Mhammad. All rights reserved.** The source code is published for viewing and
academic assessment. Please contact the author before reusing it.

This project uses third-party datasets, models and libraries under their own licences. See
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

**Datasets used:**
- FER2013 (Goodfellow et al., 2013)
- FER+ labels (Barsoum et al., 2016)
- RAF-DB (Li, Deng & Du, 2017; Li & Deng, 2019)
- KDEF (Lundqvist, Flykt & Öhman, 1998)

No dataset images are included in this repository.
