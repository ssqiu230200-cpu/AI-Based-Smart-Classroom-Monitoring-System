# Folder map (v1.4.2)

The project is in one clear top-level folder per kind of file. **No file was deleted** and no file changed its
content in the moves (only path lines, imports and header comments). The v1.3.0 layout is the Git tag `v1.3.0`;
the original layout is the tag `fyp-submitted-structure`.

## v1.4.2: the 12 parts of my presentation

**No file was moved in v1.4.2.** Every import, every launcher, the report's paths and the AI Model page's
source names stay the same. Instead, VS Code now **groups** related files: a main file shows a small arrow and
its helper files are folded under it (`explorer.fileNesting` in `.vscode/settings.json`; the portable edition
has the same groups). The exact file and line for each part: `CODE_TOUR.md`, chapter 10, first table.

| # | Part | Folder | Main file (helpers folded under it in VS Code) |
|---|---|---|---|
| 1 | CNN models and emotion recognition | `models/` | 14 model files + `labels.json` · `classifier.py` (loads and runs my CNNs) · `README.md` (what each model is) |
| 2 | Training scripts and training results | `training/` · `results/model_v3` … `model_v6b` | `train_model.py` … `train_model_v6b.py` (live: v3 + v6b) · `results/how_i_trained.md` |
| 3 | Datasets FER2013, FER+, RAF-DB, KDEF | `dataset/FER2013`, `FERPlus`, `RAF-DB`, `KDEF` (local only, never uploaded) | `dataset/README.md` · `tools/dataset_counts.py` ⟶ `prepare_ferplus.py`, `prepare_raf_db.py`, `prepare_kdef*.py`, `raf_db_*.py`, `kdef_*.py` |
| 4 | Camera, YuNet and face tracking | `core/` · `models/` | `core/engine.py` ⟶ `camera_reader.py`, `camera_check.py`, `tracker.py`, `head_pose.py`, `quality.py`, `intervals.py`, `demo.py` · `models/detector.py` + `yunet_fast.py` + `face_detection_yunet.onnx` |
| 5 | Engagement algorithm and formulas | `core/` | `core/engagement.py` ⟶ `learning_states.py`, `explain.py`, `instant_feedback.py` · settings in `config.py` (`ALERT_THRESHOLD`, …) |
| 6 | AI Teaching Coach | `core/` | `core/ai_coach.py` ⟶ `coach.py`, `advisor.py`, `f9_answer.py`, `ai_assistant.py`, `ai_prompts.py`, `lesson_summary.py`, `tips.json` |
| 7 | Smart Capture and lecturer feedback | `core/` · `web/` · `templates/` | `core/capture.py` ⟶ `capture_rules.py`, `calibration.py` (learns from the lecturer's Yes / No) · `web/capture_pages.py` ⟶ `capture_service.py`, `capture_store.py`, `capture_crypto.py`, `capture_reports.py` · `templates/review.html`, `accepted.html` |
| 8 | SQLite database, tables and privacy | `database/` (code) · `data/` (the `.db` file) | `database/db.py` ⟶ `migrations.py`, `db_writer.py`, `pending_writes.py`, `instance_lock.py` · privacy: `web/capture_crypto.py`, `templates/privacy.html`, `results/database_design.md` |
| 9 | Dashboard HTML, CSS and JavaScript | `templates/` · `static/css/` · `static/js/` | One name per page (`live_monitor.html` + `live_monitor.js`) · shared: `base.html`, `common.css`, `common.js` |
| 10 | Teacher and Admin functionality | `app.py` · `web/` · `templates/` | `app.py` (routes, roles, `admin_required`) · `web/hod_live.py` · `web/lesson_report.py` ⟶ `reports.py`, `weekly.py`, `history.py` · `templates/manage_teachers.html`, `department_weekly.html`, `my_weekly.html` |
| 11 | English, Kurdish and Malay translations | `translations/` | `en.json`, `ckb.json` (Kurdish Sorani), `ms.json` (Malay) · `web/i18n.py` · `static/css/rtl.css` · `tools/build_translations.py` ⟶ `add_*_texts.py` |
| 12 | Testing and evaluation | `tests/` · `evaluation/` · `results/` · `tools/` | `tests/` (one main test per part, the others folded under it) · `evaluation/evaluate_model.py` · `results/chapter4_results.md` · `tools/benchmark_fps.py` ⟶ speed tools · `tools/alert_test.py` ⟶ alert and engagement tests · `tools/chapter4_report.py` ⟶ `chapter4_*.py` |

v1.4.3 new files: `static/js/email_field.js` (iPad / iPhone email characters), `tests/test_manage_classes.py`,
`tools/manage_teachers_e2e.py` (browser test), `tools/add_v143_texts.py`, `results/manage_teachers_v143.json`.

Other groups in VS Code: `web/model_page.py` ⟶ AI Model page helpers · `web/evaluation.py` ⟶ observer study ·
`web/security.py` ⟶ `passwords.py` · `web/phone.py` ⟶ `online.py` · `web/health.py` ⟶ `diagnostics.py` ·
`tools/camera_test.py` ⟶ camera and tracking tests · `tools/model_report.py` ⟶ model comparisons ·
`tools/backup_database.py` ⟶ database helpers.
To see every file flat again: in `.vscode/settings.json` set `"explorer.fileNesting.enabled": false`.
Ctrl+P (find a file by name) and Ctrl+Shift+F (search) still find every file, folded or not.

## The layout

| Folder | What is inside |
|---|---|
| `app.py`, `config.py` | Start the dashboard (`python app.py`) · all settings in one place |
| `core/` | Python back end, AI part: camera loop (`engine.py`), tracking, engagement, Coach, AI assistant |
| `web/` | Python back end, dashboard part: page helpers, reports, captures, LAN / phone, translations (`i18n.py`) |
| `templates/` | HTML of every page (Jinja). Partial pieces start with `_` (`_icons.html`, `_setup_camera.html`) |
| `static/css/` | CSS: `common.css` (shared), `theme.css` + `gold.css` (theme), `rtl.css` (Kurdish), `phone.css` (phones), one file per page that needs its own |
| `static/js/` | JavaScript: `common.js` (shared) + one file per page |
| `static/fonts/`, `static/icons/`, `static/img/` | Offline fonts, app icons, decoration pictures |
| `models/` | The 14 trained model files + face detectors + `labels.json` **and the code that loads them** (`classifier.py`, `detector.py`) |
| `database/` | SQLite code: schema and queries (`db.py`), schema updates (`migrations.py`), background writer, write safety queue, one-dashboard lock. The `.db` files stay in `data/` |
| `data/` | The SQLite databases (local only, git-ignored) |
| `dataset/` | The training datasets (local only, never uploaded - not moved: the project rules say it is never touched) |
| `training/` | Training scripts (the training history) |
| `evaluation/` | Evaluation scripts and the first evaluation reports / confusion matrices |
| `results/` | All measured results (training logs, evaluations, speed, Chapter 4 evidence). Stays here: the AI Model page shows these file names as sources |
| `translations/` | Texts in English, Kurdish (Sorani) and Malay |
| `tests/` | Automated tests |
| `tools/` | Measurement, report, backup (`backup_database.py`) and helper scripts |
| `docs/` | Design documents and README screenshots |
| `scripts/` | Double-click launchers (`.bat`) |
| `archive/` | Files no longer used by the dashboard (kept, not deleted) |
| `test_videos/` | Optional video files used instead of a camera |
| `instance/` | Flask's private folder (login cookie key) - never shared |

Why the Python back end is `core/` + `web/` and not one `app/` folder: a folder named `app` next to `app.py` would
make Python import the folder instead of the file, and every launcher starts `app.py`.

## v1.4.0: no folder was moved

The layout was checked again for the presentation. It already follows the requested groups, so nothing working was
moved. Four names differ on purpose:

| Asked for | Where it is | Why it keeps its name |
|---|---|---|
| `app/` | `app.py` (routes) + `web/` (back-end helpers) | A folder `app` next to `app.py` would be imported instead of the file, and every launcher starts `app.py` |
| `datasets/` | `dataset/` | Never touched (project rule); 25 training, evaluation and tool scripts read this path |
| `evaluation/` results | `evaluation/` (scripts, first reports) + `results/` (all later measurements) | The AI Model page reads and shows the `results/...` file names as sources |
| `training/` logs and curves | `training/` (scripts) + `results/model_v3` ... `model_v6b` (logs, curves) | same reason |

New files: `models/yunet_fast.py` (faster YuNet), `tools/make_code_index.py`, `tools/capture_classes_test.py`,
`tools/two_devices_test.py`, `tools/add_v140_texts.py`, `tests/test_yunet_fast.py`, `tests/test_code_index.py`.
**To find a button, formula or table quickly: `CODE_TOUR.md`, chapter 10.**

## Page files: one name per page (v1.3.1)

| Page | HTML | CSS | JavaScript |
|---|---|---|---|
| Live Monitor | `templates/live_monitor.html` | (`common.css`, `report.css`) | `static/js/live_monitor.js` |
| Live class (Head of Department) | `templates/live_class.html` | `static/css/live_class.css` | `static/js/live_class.js` |
| System health | `templates/system_health.html` | `static/css/system_health.css` | `static/js/system_health.js`, `system_health_demo_data.js` |
| AI Model | `templates/ai_model.html` | (`common.css`) | `static/js/ai_model.js`, `ai_model_tabs.js`, `ai_model_playground.js` |
| Manage teachers | `templates/manage_teachers.html` | (`common.css`) | `static/js/manage_teachers.js` |
| Setup | `templates/setup.html` + `_setup_camera.html` | (`system_health.css`) | `static/js/setup.js`, `setup_camera.js` |
| Settings & Help | `templates/settings.html` | (`common.css`) | `static/js/settings.js`, `settings_reports.js` |
| Alerts, Records, Review, Evaluation, Observer, Lesson report | `templates/<page>.html` | (`common.css`, `report.css`) | `static/js/<page>.js` |

## v1.3.1 moves (old path → new path)

| Old path | New path |
|---|---|
| `web/templates/*.html` | `templates/*.html` |
| `web/static/*` | `static/*` |
| `web/templates/live.html`, `web/static/js/live.js` | `templates/live_monitor.html`, `static/js/live_monitor.js` |
| `web/templates/hod_live.html`, `web/static/css/hod_live.css`, `web/static/js/hod_live.js` | `templates/live_class.html`, `static/css/live_class.css`, `static/js/live_class.js` |
| `web/templates/health.html`, `web/static/css/health.css`, `web/static/js/health.js`, `web/static/js/presentation_clear.js` | `templates/system_health.html`, `static/css/system_health.css`, `static/js/system_health.js`, `static/js/system_health_demo_data.js` |
| `web/templates/model.html`, `web/static/js/model.js`, `model_tabs.js`, `playground.js` | `templates/ai_model.html`, `static/js/ai_model.js`, `ai_model_tabs.js`, `ai_model_playground.js` |
| `web/templates/manage.html`, `web/static/js/manage.js` | `templates/manage_teachers.html`, `static/js/manage_teachers.js` |
| `web/templates/_camera_setup_body.html`, `web/static/js/camera_setup.js` | `templates/_setup_camera.html`, `static/js/setup_camera.js` |
| `web/static/js/reports.js` | `static/js/settings_reports.js` |
| `web/static/css/style.css` | `static/css/common.css` |
| `web/templates/camera_setup.html` (page removed in v1.3.1, `/camera-setup` opens Setup) | `archive/unused_pages/camera_setup.html` |
| `core/classifier.py`, `core/detector.py` | `models/classifier.py`, `models/detector.py` |
| `web/db.py`, `web/db_writer.py`, `web/migrations.py`, `web/pending_writes.py`, `web/instance_lock.py` | `database/` (same names) |
| `training/evaluate_model.py`, `evaluate_v3.py`, `check_v3.py`, `evaluation_report*.txt`, `confusion_matrix*.png` | `evaluation/` (same names) |

Lines changed because of these moves: `import` lines (`from database import db`, `from models.classifier import ...`),
the Flask folders in `app.py`, file names in `render_template(...)` and `<script>` / `<link>` tags, test and tool
paths, the output paths of `evaluation/evaluate_model.py`, the portable launcher's dashboard check (`common.css`),
`.gitignore` and `maintenance/sync_all.py`. The 14 model files were not moved again and their SHA-256 checksums are
unchanged.

# v1.3.0 moves (for reference)

## Every moved file (old path → new path)

### Models → `models/`
| Old path | New path |
|---|---|
| `emotion_model_baseline.keras` | `models/emotion_model_baseline.keras` |
| `emotion_model_best.keras` | `models/emotion_model_best.keras` |
| `emotion_model_v2_best.keras` | `models/emotion_model_v2_best.keras` |
| `emotion_model_v3_best.keras` | `models/emotion_model_v3_best.keras` |
| `emotion_model_v3.onnx` | `models/emotion_model_v3.onnx` |
| `emotion_model_v4_best.keras` | `models/emotion_model_v4_best.keras` |
| `emotion_model_v4.onnx` | `models/emotion_model_v4.onnx` |
| `emotion_model_v4b_best.keras` | `models/emotion_model_v4b_best.keras` |
| `emotion_model_v4b.onnx` | `models/emotion_model_v4b.onnx` |
| `emotion_model_v4c_best.keras` | `models/emotion_model_v4c_best.keras` |
| `emotion_model_v5_best.keras` | `models/emotion_model_v5_best.keras` |
| `emotion_model_v6arch_best.keras` | `models/emotion_model_v6arch_best.keras` |
| `emotion_model_v6b_best.keras` | `models/emotion_model_v6b_best.keras` |
| `face_detection_yunet.onnx` | `models/face_detection_yunet.onnx` |
| `haarcascade_frontalface_default.xml` | `models/haarcascade_frontalface_default.xml` |
| `model/labels.json` | `models/labels.json` |

### Training history → `training/`
| Old path | New path |
|---|---|
| `train_model.py` | `training/train_model.py` |
| `train_model_v2.py` | `training/train_model_v2.py` |
| `train_model_v3.py` | `training/train_model_v3.py` |
| `train_model_v4.py` | `training/train_model_v4.py` |
| `train_model_v4b.py` | `training/train_model_v4b.py` |
| `train_model_v4c.py` | `training/train_model_v4c.py` |
| `train_model_v5.py` | `training/train_model_v5.py` |
| `train_model_v6arch.py` | `training/train_model_v6arch.py` |
| `train_model_v6b.py` | `training/train_model_v6b.py` |
| `train_v31.py` | `training/train_v31.py` |
| `evaluate_model.py` | `training/evaluate_model.py` |
| `evaluate_v3.py` | `training/evaluate_v3.py` |
| `check_v3.py` | `training/check_v3.py` |
| `evaluation_report.txt` | `training/evaluation_report.txt` |
| `evaluation_report_v2.txt` | `training/evaluation_report_v2.txt` |
| `confusion_matrix.png` | `training/confusion_matrix.png` |
| `confusion_matrix_v2.png` | `training/confusion_matrix_v2.png` |

### Launchers → `scripts/`
| Old path | New path |
|---|---|
| `open_dashboard.bat` | `scripts/open_dashboard.bat` |
| `open_database.bat` | `scripts/open_database.bat` |
| `start_camera.bat` | `scripts/start_camera.bat` |
| `start_demo.bat` | `scripts/start_demo.bat` |
| `start_online.bat` | `scripts/start_online.bat` |

### Not used any more → `archive/`
| Old path | New path |
|---|---|
| `webcam_emotion.py` | `archive/early_prototypes/webcam_emotion.py` |
| `photo_emotion.py` | `archive/early_prototypes/photo_emotion.py` |
| `test_photo.jpg` (personal, git-ignored) | `archive/personal_photos/test_photo.jpg` |
| `photo_emotion_result.jpg` (personal, git-ignored) | `archive/personal_photos/photo_emotion_result.jpg` |

### Databases → `data/` (moved automatically)
| Old path | New path |
|---|---|
| `smart_classroom.db` (+ `-wal`, `-shm`) | `data/smart_classroom.db` |
| `demo_classroom.db` (if present) | `data/demo_classroom.db` |

The real database is **not copied** by hand. It is moved the next time `app.py` starts while no other dashboard is
running (`move_old_databases` in `app.py`). All its waiting changes are first written into the main file, then the
file is moved unchanged. Until then the old file is used where it is.

## Inline CSS / JavaScript moved into `web/static/` (v1.3.0; now `static/`)

| Template | Moved to |
|---|---|
| `privacy.html` `<style>` | `web/static/css/privacy.css` |
| `student_notice.html` `<style>` | `web/static/css/student_notice.css` |
| `sus_print.html` `<style>` | `web/static/css/sus_print.css` |
| `weekly_print.html` `<style>` | `web/static/css/weekly_print.css` |
| `error.html` style attributes | classes `.error-page`, `.error-card` in `web/static/css/style.css` |
| `_cookie_notice.html` script | `web/static/js/cookie_notice.js` |
| `manage.html` script | `web/static/js/manage.js` |
| `student_notice.html`, `sus_print.html` print button | `web/static/js/print_button.js` |
| `weekly_print.html` auto print + `onclick` | `web/static/js/weekly_print.js` |

Style attributes that carry a **value from the server** (for example a bar width `style="width: 42%"`) stay in the
templates: they are data, not design. For the same reason three tiny `<script>` blocks that only hand server values to
the page scripts stay in the templates: `base.html` (emotion labels, role, texts in the chosen language),
`settings.html` (the "Reset to default" values) and `review.html` / `accepted.html` (minutes before the page locks).

## Lines changed because of the move
- `config.py`: `MODELS_DIR`, `DATA_DIR`, every model / detector / labels / database path.
- `app.py`: `move_old_databases()` (see above).
- Training scripts: model file names start with `models/`, and the folder added to `sys.path` is the project folder.
  The `PROTECTED` name lists (models that may never be overwritten) are unchanged.
- Tools and tests that open model files: `config.MODELS_DIR` instead of `config.BASE_DIR`.
- `scripts/*.bat`: `cd /d "%~dp0.."` (start from the project folder).
- `tools/make_desktop_icon.ps1`: the icon points to `scripts\open_dashboard.bat`. **An existing desktop icon still
  points to the old place: run the script again once** (`powershell -File tools\make_desktop_icon.ps1`).
