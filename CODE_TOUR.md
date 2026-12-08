# Code tour

A guided walk through the Smart Classroom Monitoring System, in the order a reader should open the files. Each
step says what the file does and which function to look at first. Line numbers change over time, so search for
the function name. The folder layout itself is described in `FOLDER_MAP.md`.

## 1. Starting the server

1. **`app.py` → `main()`** (near the end). It reads the command line (`--demo`, `--port`), moves an old database
   into `data/` if needed (`move_old_databases`), takes the one-dashboard-per-database lock
   (`web/instance_lock.py`) and calls `run_dashboard()`.
2. **`run_dashboard()`** creates the database tables (`db.init_db()`), loads the teacher's saved settings, builds
   the engine (`make_engine()`: the real camera engine or the simulated classroom), connects the
   `SessionSaver` that writes the numbers to the database, and starts the web server (`serve()`, Waitress).
3. **`config.py`**: every setting in one place - model files, face detector, camera, thresholds, alert rules,
   security. The pages and the engine read their values from here.

## 2. Login

4. **`app.py` → `login()`** (route `/login`): checks the email and password against the hashed password in the
   database, limits wrong attempts (`web/security.py`, `login_limiter`) and remembers the user in a signed cookie.
5. **`web/passwords.py`** - password hashing and rules. **`web/security.py`** - CSRF protection, security headers.
6. **`web/templates/login.html`** + **`web/static/css/style.css`** - the login page.
   After login a Teacher goes to the Live Monitor; the Head of Department (role "Administrator") goes to the
   department weekly report.

## 3. Teacher dashboard (page frame)

7. **`web/templates/base.html`** - the frame of every page after login: sidebar, language switch, user box.
   A short script at the bottom gives the page scripts the values from the server (emotion labels, role,
   texts in the chosen language). **`web/static/js/common.js`** has the helpers used on every page
   (translations `T()`, small fetch helpers).
8. **`web/i18n.py`** + **`translations/`** - every visible text in English, Kurdish (right to left) and Malay.

## 4. Live Monitor

9. **`app.py` → `live()`** (route `/live`) renders **`web/templates/live.html`**.
10. **`web/static/js/live.js`** asks the server every second for the class numbers (`/api/live`) and draws the KPI
    cards, the students list and the charts. The camera picture comes from `/video_feed` (MJPEG from memory).
11. **`app.py` → `api_live()`** returns the latest numbers kept by the engine; **`api_session()`** starts / stops
    a lesson; **`video_feed()`** streams the latest annotated picture. Nothing is written to disk.

## 5. Emotion model and YuNet (the AI part)

12. **`core/engine.py` → `CameraEngine`**: a background thread reads the camera, finds the faces, gives each face an
    anonymous ID, reads the emotion and works out the class numbers. Each picture is dropped after use.
13. **`core/detector.py` → `FaceDetector.detect()`**: YuNet (`models/face_detection_yunet.onnx`) finds the faces
    and 5 face points (Haar is still selectable in `config.py`).
14. **`core/classifier.py` → `EmotionClassifier.predict()`**: cuts each face to 48 x 48 grey, runs my CNNs
    (live set: v3 + v6b, from `models/`) and returns the 7 emotion probabilities in the order of `models/labels.json`.
15. **`core/tracker.py` → `CentroidTracker.update()`**: anonymous IDs (S01, S02 …) from position only, reset every
    lesson. No face recognition.
16. **`core/engagement.py`**: emotion → engagement level (High / Medium / Low), smoothing, class engagement %,
    low-engagement share %, and the alert rule (`AlertMonitor.update()`).
17. **`training/`**: how the CNNs were trained (`train_model_v3.py` … `train_model_v6b.py`);
    **`results/model_v3` … `results/model_v6b`**: their training logs, curves and test results.

## 6. Database

18. **`web/db.py`**: one SQLite file (`data/smart_classroom.db`). The `CREATE TABLE` lines near the top show
    everything that is stored: accounts (hashed passwords), classes, lessons (`sessions`), per-second numbers
    (`records`), minutes, alerts, settings, Coach messages. **Numbers only - no images, video or names of students.**
19. **`web/migrations.py`** - safe upgrades of the database layout; **`web/db_writer.py`** - one background thread
    writes the numbers, so the camera loop never waits.
20. **`web/history.py` → `SessionSaver`** - receives each second's numbers from the engine and saves them.

## 7. Reports

21. **`app.py` → `lesson_report_page()`** (route `/report/<id>`) + **`web/lesson_report.py`** - the report after
    a lesson: engagement over time, alerts, marked moments, the lesson summary.
22. **`web/reports.py`**, **`web/weekly.py`** - weekly summaries and CSV export; **`web/templates/records.html`** -
    the list of past lessons.

## 8. Head of Department

23. **`app.py` → `department_weekly_page()`** (route `/records/department-week`) - all teachers' weekly numbers.
24. **`app.py` → `manage()`** + **`web/templates/manage.html`** + **`web/static/js/manage.js`** - add teachers and
    classes.
25. **`app.py` → `health_page()`** + **`web/health.py`** - System health (database, model, camera, disk).
26. The **live class view for the Head of Department** (view only, no camera on the HoD laptop) is described in
    `TEACHER_DEMO_GUIDE.md` and starts at route `/hod/live`.

## 9. Tests

27. **`tests/`** - run all with `venv\Scripts\python.exe -m unittest discover -s tests`. The tests always use
    temporary databases (`config.py`, "Test isolation"); `tests/test_model_intelligence.py` checks that the
    14 model files are unchanged (SHA-256).
