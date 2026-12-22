# Folder map (v1.4.4)

The project is in one clear top-level folder per kind of file. **No file was deleted** and no file changed its
content in the moves (only path lines, imports and header comments). Earlier layouts: Git tags `before-v1.4.4`,
`v1.3.0` and `fyp-submitted-structure` (the original).

## v1.4.4: what was really reorganised

**Moved: the 87 scripts of `tools/`** (before: all in one flat folder) into 8 topic folders. Only the paths that
point at them were updated (tests, launchers, the sync script, `database/db.py`'s safety copy, comments). The
dashboard itself does not use these scripts.

**Not moved, on purpose** (moving would break things or change evidence):

| Stays | Why |
|---|---|
| `core/`, `web/` (Python packages) | About 290 imports and many tests name these modules exactly; moving them would change working code. Instead: a `README.md` in each folder ("what is where") and VS Code grouping (a main file with its helpers folded under it) |
| `models/` (14 trained model files) | Must not change; `config.py` and the portable / public editions read them there |
| `dataset/`, `data/` (databases) | Never touched (project rule) |
| `results/` | The AI Model page shows these file names as sources; the report quotes them |
| `app.py` | Every launcher starts it; a folder `app/` next to it would be imported instead of the file |

New "what is where" files (open the folder in VS Code, the README is the first file): `core/README.md`,
`web/README.md`, `database/README.md`, `templates/README.md` (also `static/`), `translations/README.md`,
`tests/README.md`, `tools/README.md`.

### Before (v1.4.3) → after (v1.4.4)

```
BEFORE                                        AFTER
SmartClassroomProject/                        SmartClassroomProject/
  app.py, config.py                             app.py, config.py                      (unchanged)
  core/        24 .py + tips.json               core/   + README.md (what is where)
  web/         26 .py                           web/    + README.md
  models/      14 models + loaders              models/                                (unchanged)
  database/    6 .py                            database/ + README.md
  training/, evaluation/, results/              training/, evaluation/, results/       (unchanged)
  templates/   29 .html                         templates/ + README.md (also static/)
  static/      css/ js/ fonts/ icons/ img/      static/                                (unchanged)
  translations/                                 translations/ + README.md
  tests/       102 test files                   tests/  + README.md
  tools/       87 scripts, all in one folder    tools/  + README.md
                                                  camera/        9  camera, faces, simulated class
                                                  speed/        12  FPS and latency
                                                  models/       18  CNN comparisons, ONNX, Grad-CAM
                                                  datasets/      9  FER2013, FER+, RAF-DB, KDEF
                                                  evaluation/   11  alerts, engagement, Chapter 4
                                                  dashboard/     8  browser tests, code index, icons
                                                  database/      5  backup, upgrade, accounts
                                                  translations/ 15  the 3 languages
  docs/, scripts/, archive/, dataset/, data/    docs/, scripts/, archive/, dataset/, data/  (unchanged)
```

## The 14 parts of my presentation (where to click in VS Code)

| # | Part | Open first | Helpers (folded under it in VS Code) |
|---|---|---|---|
| 1 | Main application and configuration | `app.py` (`main`, `run_dashboard`) · `config.py` | `VERSION`, `requirements.txt`, `README.md` |
| 2 | CNN models and model loading | `models/classifier.py` · `models/README.md` | the 14 model files, `labels.json` |
| 3 | Training code and training history | `training/train_model_v3.py`, `train_model_v6b.py` (live) · `training/README.md` | `results/how_i_trained.md`, `results/model_v3` … `model_v6b` |
| 4 | Datasets | `dataset/README.md` (FER2013, FERPlus, RAF-DB, KDEF; local only) | `tools/datasets/` (`prepare_*.py`, `dataset_counts.py`) |
| 5 | Camera and YuNet face detection | `core/engine.py` (`_run_camera`) · `models/detector.py` | `camera_reader.py`, `camera_check.py`, `tracker.py`, `head_pose.py`, `quality.py` · `models/yunet_fast.py` |
| 6 | Emotion recognition and engagement algorithms | `models/classifier.py` (`predict`) · `core/engagement.py` | `learning_states.py`, `explain.py`, `instant_feedback.py` |
| 7 | AI Teaching Coach | `core/ai_coach.py` | `coach.py`, `advisor.py`, `f9_answer.py`, `ai_assistant.py`, `ai_prompts.py`, `lesson_summary.py`, `tips.json` |
| 8 | Smart Capture and privacy | `core/capture.py` · `web/capture_pages.py` · `templates/privacy.html` | `capture_rules.py`, `calibration.py` · `capture_service.py` (3 gates), `capture_store.py`, `capture_crypto.py`, `capture_reports.py` |
| 9 | SQLite database and migrations | `database/db.py` · `database/README.md` | `migrations.py`, `db_writer.py`, `pending_writes.py`, `instance_lock.py` · `tools/database/` |
| 10 | Backend routes and authentication | `app.py` (`login`, `login_required`, `admin_required`, every `/api/...`) · `web/security.py` | `passwords.py` · `web/README.md` |
| 11 | Dashboard HTML, CSS and JavaScript | `templates/README.md` · `templates/base.html` · `static/css/common.css` · `static/js/common.js` | one name per page (`live_monitor.html` + `live_monitor.js`) |
| 12 | English, Kurdish and Malay translations | `translations/README.md` · `web/i18n.py` | `en.json`, `ckb.json`, `ms.json` · `tools/translations/` |
| 13 | Evaluation results and tests | `tests/README.md` · `evaluation/evaluate_model.py` · `results/chapter4_results.md` | `tools/evaluation/`, `tools/speed/` |
| 14 | Documentation and launch scripts | `README.md`, `FOLDER_MAP.md`, `CODE_TOUR.md`, `TEACHER_DEMO_GUIDE.md`, `CHANGELOG.md` · `scripts/` (`.bat`) | `docs/` |

The exact file and line of every button, formula and table: `CODE_TOUR.md`, chapter 10.
VS Code grouping: `explorer.fileNesting` in `.vscode/settings.json` (also in the portable edition). To see every
file flat: set `"explorer.fileNesting.enabled": false`. Ctrl+P and Ctrl+Shift+F still find every file.

### Every moved tool (old path → new path)

| Folder | Files (were `tools/<name>`, now `tools/<folder>/<name>`) |
|---|---|
| `tools/translations/` | `add_dataset_texts.py`, `add_fix5_texts.py`, `add_fix6_texts.py`, `add_fix7_texts.py`, `add_health_texts.py`, `add_jobs_texts.py`, `add_part1_texts.py`, `add_part2_texts.py`, `add_v130_texts.py`, `add_v131_texts.py`, `add_v140_texts.py`, `add_v143_texts.py`, `build_translations.py`, `check_english_left.py`, `list_capture_texts.py` |
| `tools/datasets/` | `dataset_counts.py`, `prepare_ferplus.py`, `prepare_kdef.py`, `prepare_kdef_profile.py`, `prepare_raf_db.py`, `raf_db_checks.py`, `raf_db_test.py`, `kdef_baseline.py`, `kdef_profile_test.py` |
| `tools/models/` | `model_report.py`, `export_onnx.py`, `gradcam.py`, `final_candidates.py`, `v4_compare.py`, `v4b_compare.py`, `v4c_compare.py`, `v4c_report.py`, `v5_compare.py`, `v5_mix_test.py`, `v6b_bias_retune.py`, `v6b_compare.py`, `v6b_poster_numbers.py`, `build_playground_data.py`, `pose_warp.py`, `alignment_test.py`, `robustness_test.py`, `step1_calibration.py` |
| `tools/camera/` | `camera_test.py`, `check_camera.py`, `webcam_test.py`, `tracking_test.py`, `tiled_detection_test.py`, `synthetic_classroom.py`, `clahe_test.py`, `engine_test.py`, `acting_test.py` |
| `tools/speed/` | `benchmark_fps.py`, `benchmark_multicue.py`, `speed_no_camera.py`, `speed_part5.py`, `step1_speed.py`, `cnn_timing.py`, `page_timing.py`, `live_profile.py`, `lan_speed_test.py`, `capture_fps_test.py`, `tile_timing_test.py`, `part1_cost.py` |
| `tools/evaluation/` | `alert_test.py`, `engagement_eval.py`, `step_h_eval.py`, `calibration_experiment.py`, `chapter4_charts.py`, `chapter4_diagrams.py`, `chapter4_facts.py`, `chapter4_report.py`, `chapter4_screenshots.py`, `take_screenshots.py`, `ai_test_call.py` |
| `tools/dashboard/` | `two_devices_test.py`, `capture_classes_test.py`, `manage_teachers_e2e.py`, `start_online.py`, `make_code_index.py`, `make_app_icons.py`, `make_desktop_icon.ps1`, `cut_crystal.py` |
| `tools/database/` | `backup_database.py`, `migrate_database.py`, `open_database_copy.bat`, `create_user.py`, `seed_demo.py` |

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
| `tools/` | Scripts run by hand, one folder per topic (v1.4.4): `camera/`, `speed/`, `models/`, `datasets/`, `evaluation/`, `dashboard/`, `database/`, `translations/` |
| `docs/` | Design documents and README screenshots |
| `scripts/` | Double-click launchers (`.bat`) |
| `archive/` | Files no longer used by the dashboard (kept, not deleted) |
| `test_videos/` | Optional video files used instead of a camera |
| `instance/` | Flask's private folder (login cookie key) - never shared |

Why the Python back end is `core/` + `web/` and not one `app/` folder: a folder named `app` next to `app.py` would
make Python import the folder instead of the file, and every launcher starts `app.py`.

## v1.4.2 / v1.4.3 (for reference)

v1.4.2 added the VS Code grouping and the 12-part table (now the 14-part table above). v1.4.3 new files: `static/js/email_field.js`, `tests/test_manage_classes.py`, `tools/dashboard/manage_teachers_e2e.py`, `tools/translations/add_v143_texts.py`, `results/manage_teachers_v143.json`.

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
