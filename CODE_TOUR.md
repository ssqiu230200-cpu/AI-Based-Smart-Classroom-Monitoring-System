# Code tour

A guided walk through the Smart Classroom Monitoring System, in the order a reader should open the files. Each
step says what the file does and which function to look at first. Line numbers change over time, so search for
the function name. The folder layout itself is described in `FOLDER_MAP.md`.

**For the presentation:** chapter 10 starts with a table of the 12 parts (CNN models, training, datasets,
camera / YuNet / tracking, engagement formulas, AI Teaching Coach, Smart Capture and lecturer feedback, database
and privacy, dashboard HTML / CSS / JS, Teacher and Admin, translations, testing) with the exact file and line to
open first. In VS Code, helper files are folded under their main file (v1.4.2, see `FOLDER_MAP.md`).

## 1. Starting the server

1. **`app.py` → `main()`** (near the end). It reads the command line (`--demo`, `--port`), moves an old database
   into `data/` if needed (`move_old_databases`), takes the one-dashboard-per-database lock
   (`database/instance_lock.py`) and calls `run_dashboard()`.
2. **`run_dashboard()`** creates the database tables (`db.init_db()`), loads the teacher's saved settings, builds
   the engine (`make_engine()`: the real camera engine or the simulated classroom), connects the
   `SessionSaver` that writes the numbers to the database, and starts the web server (`serve()`, Waitress).
3. **`config.py`**: every setting in one place - model files, face detector, camera, thresholds, alert rules,
   security. The pages and the engine read their values from here.

## 2. Login

4. **`app.py` → `login()`** (route `/login`): checks the email and password against the hashed password in the
   database, limits wrong attempts (`web/security.py`, `login_limiter`) and remembers the user in a signed cookie.
5. **`web/passwords.py`** - password hashing and rules. **`web/security.py`** - CSRF protection, security headers.
6. **`templates/login.html`** + **`static/css/common.css`** - the login page.
   After login a Teacher goes to the Live Monitor; the Head of Department (role "Administrator") goes to the
   department weekly report.

## 3. Teacher dashboard (page frame)

7. **`templates/base.html`** - the frame of every page after login: sidebar, language switch, user box.
   A short script at the bottom gives the page scripts the values from the server (emotion labels, role,
   texts in the chosen language). **`static/js/common.js`** has the helpers used on every page
   (translations `T()`, small fetch helpers).
8. **`web/i18n.py`** + **`translations/`** - every visible text in English, Kurdish (right to left) and Malay.

## 4. Live Monitor

9. **`app.py` → `live()`** (route `/live`) renders **`templates/live_monitor.html`**.
10. **`static/js/live_monitor.js`** asks the server every second for the class numbers (`/api/live`) and draws the KPI
    cards, the students list and the charts. The camera picture comes from `/video_feed` (MJPEG from memory).
11. **`app.py` → `api_live()`** returns the latest numbers kept by the engine; **`api_session()`** starts / stops
    a lesson; **`video_feed()`** streams the latest annotated picture. Nothing is written to disk.

## 5. Emotion model and YuNet (the AI part)

12. **`core/engine.py` → `CameraEngine`**: a background thread reads the camera, finds the faces, gives each face an
    anonymous ID, reads the emotion and works out the class numbers. Each picture is dropped after use.
13. **`models/detector.py` → `FaceDetector.detect()`**: YuNet (`models/face_detection_yunet.onnx`) finds the faces
    and 5 face points (Haar is still selectable in `config.py`).
14. **`models/classifier.py` → `EmotionClassifier.predict()`**: cuts each face to 48 x 48 grey, runs my CNNs
    (live set: v3 + v6b, from `models/`) and returns the 7 emotion probabilities in the order of `models/labels.json`.
15. **`core/tracker.py` → `CentroidTracker.update()`**: anonymous IDs (S01, S02 …) from position only, reset every
    lesson. No face recognition.
16. **`core/engagement.py`**: emotion → engagement level (High / Medium / Low), smoothing, class engagement %,
    low-engagement share %, and the alert rule (`AlertMonitor.update()`).
17. **`training/`**: how the CNNs were trained (`train_model_v3.py` … `train_model_v6b.py`);
    **`results/model_v3` … `results/model_v6b`**: their training logs, curves and test results.

## 6. Database

18. **`database/db.py`**: one SQLite file (`data/smart_classroom.db`). The `CREATE TABLE` lines near the top show
    everything that is stored: accounts (hashed passwords), classes, lessons (`sessions`), per-second numbers
    (`records`), minutes, alerts, settings, Coach messages. **Numbers only - no images, video or names of students.**
19. **`database/migrations.py`** - safe upgrades of the database layout; **`database/db_writer.py`** - one background thread
    writes the numbers, so the camera loop never waits.
20. **`web/history.py` → `SessionSaver`** - receives each second's numbers from the engine and saves them.

## 7. Reports

21. **`app.py` → `lesson_report_page()`** (route `/report/<id>`) + **`web/lesson_report.py`** - the report after
    a lesson: engagement over time, alerts, marked moments, the lesson summary.
22. **`web/reports.py`**, **`web/weekly.py`** - weekly summaries and CSV export; **`templates/records.html`** -
    the list of past lessons.

## 8. Head of Department

23. **`app.py` → `department_weekly_page()`** (route `/records/department-week`) - all teachers' weekly numbers.
24. **`app.py` → `manage()`** + **`templates/manage_teachers.html`** + **`static/js/manage_teachers.js`** - add teachers and
    classes.
25. **`app.py` → `health_page()`** + **`web/health.py`** - System health (database, model, camera, disk).
26. The **live class view for the Head of Department** (view only, no camera on the HoD laptop) is described in
    `TEACHER_DEMO_GUIDE.md` and starts at route `/hod/live`.

## 9. Tests

27. **`tests/`** - run all with `venv\Scripts\python.exe -m unittest discover -s tests`. The tests always use
    temporary databases (`config.py`, "Test isolation"); `tests/test_model_intelligence.py` checks that the
    14 model files are unchanged (SHA-256).

<!-- INDEX START (made by tools/make_code_index.py - do not edit by hand) -->

## 10. Where is it? (exact file and line)

In VS Code press **Ctrl+P**, type for example `app.py:120` and Enter. Ctrl+click on a name goes to its
definition. The lines below are looked up in the code by `tools/make_code_index.py`; run it again after a change.

### The 12 parts of my presentation (folder → first file and line to open)

| Part | Folder | Start here |
|---|---|---|
| 1. CNN models and emotion recognition | `models/` | [`models/README.md:3`](models/README.md#L3) · [`models/classifier.py:139`](models/classifier.py#L139) · [`config.py:75`](config.py#L75) |
| 2. Training scripts and training results | `training/` + `results/model_v3` … `results/model_v6b` | [`training/README.md:1`](training/README.md#L1) · [`training/train_model_v6b.py:31`](training/train_model_v6b.py#L31) · [`results/how_i_trained.md:1`](results/how_i_trained.md#L1) · [`results/model_v6b/comparison.md:13`](results/model_v6b/comparison.md#L13) |
| 3. Datasets: FER2013, FER+, RAF-DB, KDEF | `dataset/` (local only) + `tools/prepare_*.py` | [`dataset/README.md:1`](dataset/README.md#L1) · [`tools/prepare_ferplus.py:42`](tools/prepare_ferplus.py#L42) · [`tools/prepare_raf_db.py:32`](tools/prepare_raf_db.py#L32) · [`tools/prepare_kdef.py:58`](tools/prepare_kdef.py#L58) · [`results/datasets.json:2`](results/datasets.json#L2) |
| 4. Camera, YuNet and face tracking | `core/` (engine group) + `models/detector.py` | [`core/camera_reader.py:18`](core/camera_reader.py#L18) · [`core/engine.py:539`](core/engine.py#L539) · [`models/detector.py:70`](models/detector.py#L70) · [`models/yunet_fast.py:39`](models/yunet_fast.py#L39) · [`core/tracker.py:117`](core/tracker.py#L117) |
| 5. Engagement algorithm and formulas | `core/engagement.py` (engagement group) | [`core/engagement.py:20`](core/engagement.py#L20) · [`core/engagement.py:216`](core/engagement.py#L216) · [`core/engagement.py:299`](core/engagement.py#L299) · [`config.py:443`](config.py#L443) |
| 6. AI Teaching Coach | `core/ai_coach.py` (Coach group) + `core/tips.json` | [`core/ai_coach.py:88`](core/ai_coach.py#L88) · [`core/coach.py:53`](core/coach.py#L53) · [`core/tips.json`](core/tips.json) · [`core/ai_assistant.py:28`](core/ai_assistant.py#L28) |
| 7. Smart Capture and lecturer feedback | `core/capture.py` + `web/capture_pages.py` (capture groups) | [`core/capture.py:149`](core/capture.py#L149) · [`web/capture_service.py:31`](web/capture_service.py#L31) · [`templates/review.html:2`](templates/review.html#L2) · [`web/capture_pages.py:283`](web/capture_pages.py#L283) · [`core/calibration.py:25`](core/calibration.py#L25) · [`core/ai_coach.py:144`](core/ai_coach.py#L144) |
| 8. SQLite database, tables and privacy | `database/` (code) + `data/` (the .db file) | [`database/db.py:3`](database/db.py#L3) · [`database/db.py:329`](database/db.py#L329) · [`database/migrations.py:3`](database/migrations.py#L3) · [`web/capture_crypto.py:44`](web/capture_crypto.py#L44) · [`app.py:1927`](app.py#L1927) |
| 9. Dashboard HTML, CSS and JavaScript | `templates/` + `static/css/` + `static/js/` (one name per page) | [`templates/base.html:1`](templates/base.html#L1) · [`templates/live_monitor.html:56`](templates/live_monitor.html#L56) · [`static/css/common.css:2`](static/css/common.css#L2) · [`static/js/common.js:2`](static/js/common.js#L2) |
| 10. Teacher and Admin functionality | `app.py` (routes) + `web/hod_live.py`, `web/weekly.py` | [`database/db.py:62`](database/db.py#L62) · [`app.py:480`](app.py#L480) · [`app.py:98`](app.py#L98) · [`app.py:859`](app.py#L859) · [`app.py:575`](app.py#L575) · [`web/hod_live.py:66`](web/hod_live.py#L66) |
| 11. English, Kurdish and Malay translations | `translations/` + `web/i18n.py` | [`translations/en.json`](translations/en.json) · [`translations/ckb.json`](translations/ckb.json) · [`translations/ms.json`](translations/ms.json) · [`web/i18n.py:83`](web/i18n.py#L83) · [`tools/build_translations.py:58`](tools/build_translations.py#L58) · [`static/css/rtl.css:1`](static/css/rtl.css#L1) |
| 12. Testing and evaluation | `tests/` + `evaluation/` + `results/` + `tools/benchmark_fps.py` | [`tests/test_engagement.py:31`](tests/test_engagement.py#L31) · [`evaluation/evaluate_model.py:41`](evaluation/evaluate_model.py#L41) · [`tools/benchmark_fps.py:141`](tools/benchmark_fps.py#L141) · [`web/evaluation.py:32`](web/evaluation.py#L32) · [`results/chapter4_results.md:1`](results/chapter4_results.md#L1) |

### Dashboard buttons (button in the page → what it does in the browser → what the server does)

| They point at | Open |
|---|---|
| Sign in | [`templates/login.html:110`](templates/login.html#L110) → [`app.py:435`](app.py#L435) |
| Log out | [`templates/base.html:99`](templates/base.html#L99) → [`app.py:492`](app.py#L492) |
| Start session / Stop session | [`templates/live_monitor.html:56`](templates/live_monitor.html#L56) → [`static/js/live_monitor.js:631`](static/js/live_monitor.js#L631) → [`app.py:1324`](app.py#L1324) |
| Start a lesson (window) | [`templates/live_monitor.html:158`](templates/live_monitor.html#L158) → [`static/js/live_monitor.js:682`](static/js/live_monitor.js#L682) → [`app.py:1324`](app.py#L1324) |
| Activity (Lecture / Group / Quiz / Video) | [`templates/live_monitor.html:40`](templates/live_monitor.html#L40) → [`static/js/live_monitor.js:710`](static/js/live_monitor.js#L710) → [`app.py:1401`](app.py#L1401) |
| Share class with admin / Stop sharing | [`templates/live_monitor.html:51`](templates/live_monitor.html#L51) → [`static/js/live_monitor.js:1015`](static/js/live_monitor.js#L1015) → [`app.py:1283`](app.py#L1283) |
| Presenting | [`templates/live_monitor.html:46`](templates/live_monitor.html#L46) → [`static/js/live_monitor.js:715`](static/js/live_monitor.js#L715) |
| Hide labels | [`templates/live_monitor.html:193`](templates/live_monitor.html#L193) → [`static/js/live_monitor.js:755`](static/js/live_monitor.js#L755) → [`app.py:1468`](app.py#L1468) |
| Full screen | [`templates/live_monitor.html:194`](templates/live_monitor.html#L194) → [`static/js/live_monitor.js:762`](static/js/live_monitor.js#L762) |
| Pause capture | [`templates/live_monitor.html:32`](templates/live_monitor.html#L32) → [`static/js/live_monitor.js:158`](static/js/live_monitor.js#L158) → [`app.py:824`](app.py#L824) |
| Ask now · F9 | [`templates/live_monitor.html:284`](templates/live_monitor.html#L284) → [`static/js/common.js:276`](static/js/common.js#L276) → [`app.py:1427`](app.py#L1427) |
| Useful / Not useful (AI Coach tip) | [`static/js/live_monitor.js:347`](static/js/live_monitor.js#L347) → [`core/ai_coach.py:144`](core/ai_coach.py#L144) |
| Export CSV (Records) | [`templates/records.html:44`](templates/records.html#L44) → [`app.py:673`](app.py#L673) → [`web/lesson_report.py:188`](web/lesson_report.py#L188) |
| Export as PDF | [`templates/lesson_report.html:18`](templates/lesson_report.html#L18) → [`static/js/lesson_report.js:19`](static/js/lesson_report.js#L19) |
| Yes, correct / No, wrong (Review) | [`templates/review.html:137`](templates/review.html#L137) → [`web/capture_pages.py:283`](web/capture_pages.py#L283) |
| Save changes (Settings) | [`templates/settings.html:426`](templates/settings.html#L426) → [`static/js/settings.js:105`](static/js/settings.js#L105) → [`app.py:958`](app.py#L958) |
| Change password | [`templates/settings.html:54`](templates/settings.html#L54) → [`app.py:1032`](app.py#L1032) |
| Check camera | [`templates/_setup_camera.html:8`](templates/_setup_camera.html#L8) → [`app.py:1092`](app.py#L1092) |
| LAN mode switch + QR code | [`templates/system_health.html:145`](templates/system_health.html#L145) → [`app.py:660`](app.py#L660) → [`web/phone.py:43`](web/phone.py#L43) |

### Head of Department (role “Administrator”)

| They point at | Open |
|---|---|
| Watch Live Class (mode of the Live Monitor) | [`templates/department_weekly.html:20`](templates/department_weekly.html#L20) → [`templates/live_monitor.html:16`](templates/live_monitor.html#L16) → [`static/js/live_monitor.js:93`](static/js/live_monitor.js#L93) → [`app.py:500`](app.py#L500) |
| Watching: the same numbers, view only | [`app.py:1186`](app.py#L1186) → [`static/css/common.css:1260`](static/css/common.css#L1260) |
| Stop sharing hides the lesson | [`app.py:1221`](app.py#L1221) → [`core/engine.py:451`](core/engine.py#L451) |
| The same camera picture for everybody | [`app.py:1479`](app.py#L1479) → [`app.py:1520`](app.py#L1520) → [`core/engine.py:383`](core/engine.py#L383) |
| Which lessons are available by themselves | [`web/hod_live.py:66`](web/hod_live.py#L66) → [`config.py:581`](config.py#L581) |
| “Head of Department is viewing” (teacher) | [`templates/live_monitor.html:26`](templates/live_monitor.html#L26) → [`web/hod_live.py:42`](web/hod_live.py#L42) |
| Open My Camera (laptop only) | [`templates/department_weekly.html:21`](templates/department_weekly.html#L21) → [`templates/live_monitor.html:18`](templates/live_monitor.html#L18) → [`app.py:500`](app.py#L500) |
| On a phone: no camera, no Start / Stop | [`app.py:203`](app.py#L203) → [`app.py:226`](app.py#L226) |
| Add teacher / Add class | [`templates/manage_teachers.html:17`](templates/manage_teachers.html#L17) → [`app.py:1951`](app.py#L1951) → [`app.py:1969`](app.py#L1969) |
| Capture allowed (per class) | [`templates/manage_teachers.html:67`](templates/manage_teachers.html#L67) → [`app.py:808`](app.py#L808) |
| Department weekly report | [`templates/department_weekly.html:26`](templates/department_weekly.html#L26) → [`web/weekly.py:156`](web/weekly.py#L156) |

### Who may do what (roles)

| They point at | Open |
|---|---|
| The three roles | [`database/db.py:62`](database/db.py#L62) |
| First page after login, per role | [`app.py:480`](app.py#L480) |
| Must be signed in / must be admin | [`app.py:85`](app.py#L85) → [`app.py:98`](app.py#L98) |
| A teacher sees only their own data | [`app.py:109`](app.py#L109) |
| A Viewer cannot change anything | [`app.py:176`](app.py#L176) |
| Only the lesson's teacher controls it | [`app.py:1263`](app.py#L1263) |
| Menu items per role | [`templates/base.html:49`](templates/base.html#L49) |

### AI and algorithms

| They point at | Open |
|---|---|
| Camera loop (the main AI loop) | [`core/engine.py:539`](core/engine.py#L539) |
| Face detection (YuNet) | [`models/detector.py:70`](models/detector.py#L70) → [`models/yunet_fast.py:39`](models/yunet_fast.py#L39) |
| Small faces at the back (tiles) | [`models/detector.py:132`](models/detector.py#L132) |
| Emotion model (my CNNs) | [`models/classifier.py:139`](models/classifier.py#L139) → [`config.py:75`](config.py#L75) |
| CNN layers | [`training/train_model_v2.py:127`](training/train_model_v2.py#L127) → [`training/train_model_v6arch.py:29`](training/train_model_v6arch.py#L29) |
| Mixing the two models by head turn | [`models/classifier.py:79`](models/classifier.py#L79) |
| Anonymous IDs (tracking) | [`core/tracker.py:117`](core/tracker.py#L117) |
| Head direction | [`core/head_pose.py:32`](core/head_pose.py#L32) |
| Dark / blurred faces are skipped | [`core/quality.py:13`](core/quality.py#L13) |
| Alert rule | [`core/engagement.py:299`](core/engagement.py#L299) → [`config.py:443`](config.py#L443) |
| Instant banner rule | [`core/instant_feedback.py:60`](core/instant_feedback.py#L60) |
| Learning states | [`core/learning_states.py:24`](core/learning_states.py#L24) |
| AI Coach (every 30 s) | [`core/ai_coach.py:88`](core/ai_coach.py#L88) → [`core/ai_coach.py:123`](core/ai_coach.py#L123) |
| F9 answer | [`core/f9_answer.py:140`](core/f9_answer.py#L140) |
| Capture rule (2 of 3 reads) | [`core/capture.py:149`](core/capture.py#L149) |
| Capture gates (consent) | [`web/capture_service.py:31`](web/capture_service.py#L31) → [`web/capture_store.py:262`](web/capture_store.py#L262) |

### Formulas

| They point at | Open |
|---|---|
| Class engagement % = (High × 1 + Medium × 0.5) / total × 100 | [`core/engagement.py:216`](core/engagement.py#L216) |
| Low-engagement share % = Low / total × 100 | [`core/engagement.py:219`](core/engagement.py#L219) |
| Emotion → High / Medium / Low | [`models/labels.json:7`](models/labels.json#L7) → [`core/engagement.py:20`](core/engagement.py#L20) |
| Smoothing (EMA) | [`core/engagement.py:57`](core/engagement.py#L57) |
| Temperature scaling | [`models/classifier.py:62`](models/classifier.py#L62) |
| Emotion bias | [`models/classifier.py:88`](models/classifier.py#L88) |
| Good / Watch / Act | [`core/coach.py:53`](core/coach.py#L53) |
| SUS score | [`web/evaluation.py:32`](web/evaluation.py#L32) |

### Models, datasets and training

| They point at | Open |
|---|---|
| The 14 model files | [`models/README.md:3`](models/README.md#L3) |
| Emotion order and levels | [`models/labels.json:6`](models/labels.json#L6) |
| Datasets (counts, sources, licences) | [`dataset/README.md:1`](dataset/README.md#L1) → [`results/datasets.json:2`](results/datasets.json#L2) |
| Training of v3 / v6b (live models) | [`training/train_model_v3.py:2`](training/train_model_v3.py#L2) → [`training/train_model_v6b.py:31`](training/train_model_v6b.py#L31) |
| Training logs, curves, comparisons | [`results/model_v6b/comparison.md:13`](results/model_v6b/comparison.md#L13) |
| First evaluation (accuracy, F1) | [`evaluation/evaluate_model.py:41`](evaluation/evaluate_model.py#L41) |

### Saving and security

| They point at | Open |
|---|---|
| Each second is saved | [`web/history.py:21`](web/history.py#L21) → [`database/db.py:675`](database/db.py#L675) |
| What happens at Stop | [`web/history.py:79`](web/history.py#L79) |
| Password hashing (bcrypt) | [`web/passwords.py:41`](web/passwords.py#L41) |
| Lock after wrong passwords | [`web/security.py:70`](web/security.py#L70) |
| Photo encryption | [`web/capture_crypto.py:44`](web/capture_crypto.py#L44) |
| Deletion after 7 days | [`web/capture_store.py:577`](web/capture_store.py#L577) |
| Audit log (hash chain) | [`web/capture_store.py:664`](web/capture_store.py#L664) |
| Languages, right to left | [`web/i18n.py:83`](web/i18n.py#L83) → [`static/css/rtl.css:1`](static/css/rtl.css#L1) |

### Database tables (31)

| Table | Made in |
|---|---|
| `alert_suggestions` | [`database/db.py:212`](database/db.py#L212) |
| `alerts` | [`database/db.py:198`](database/db.py#L198) |
| `capture_audit_log` | [`web/capture_store.py:79`](web/capture_store.py#L79) |
| `capture_calibration` | [`web/capture_store.py:98`](web/capture_store.py#L98) |
| `capture_cleanup_log` | [`web/capture_store.py:90`](web/capture_store.py#L90) |
| `capture_review_numbers` | [`web/capture_store.py:111`](web/capture_store.py#L111) |
| `classes` | [`database/db.py:178`](database/db.py#L178) |
| `coach_checks` | [`database/db.py:232`](database/db.py#L232) |
| `coach_messages` | [`database/db.py:228`](database/db.py#L228) |
| `coach_tip_feedback` | [`database/db.py:265`](database/db.py#L265) |
| `critical_captures` | [`web/capture_store.py:62`](web/capture_store.py#L62) |
| `emotion_priority` | [`web/capture_store.py:51`](web/capture_store.py#L51) |
| `feedback` | [`database/db.py:206`](database/db.py#L206) |
| `insights` | [`database/db.py:203`](database/db.py#L203) |
| `instant_alerts` | [`database/db.py:260`](database/db.py#L260) |
| `lesson_consent` | [`web/capture_store.py:56`](web/capture_store.py#L56) |
| `lesson_summaries` | [`database/db.py:221`](database/db.py#L221) |
| `login_events` | [`database/db.py:245`](database/db.py#L245) |
| `observation_gaps` | [`database/migrations.py:77`](database/migrations.py#L77) |
| `observer_ratings` | [`database/db.py:249`](database/db.py#L249) |
| `real_class_checks` | [`database/db.py:237`](database/db.py#L237) |
| `records` | [`database/db.py:184`](database/db.py#L184) |
| `schema_migrations` | [`database/migrations.py:47`](database/migrations.py#L47) |
| `session_minutes` | [`database/db.py:188`](database/db.py#L188) |
| `session_summary` | [`database/db.py:193`](database/db.py#L193) |
| `sessions` | [`database/db.py:181`](database/db.py#L181) |
| `settings` | [`database/db.py:211`](database/db.py#L211) |
| `sus_answers` | [`database/db.py:242`](database/db.py#L242) |
| `tip_feedback` | [`database/db.py:215`](database/db.py#L215) |
| `users` | [`database/db.py:175`](database/db.py#L175) |
| `weekly_sentences` | [`database/db.py:224`](database/db.py#L224) |

<!-- INDEX END -->
