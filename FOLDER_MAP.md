# Folder map (v1.3.0)

In v1.3.0 the project folder was tidied into a few clear top-level folders. **No file was deleted, renamed or
changed in content** (except path lines and a header comment, see the end). The old layout can always be restored
with the Git tag `fyp-submitted-structure`.

## The new layout

| Folder | What is inside |
|---|---|
| `app.py`, `config.py` | Start the dashboard (`python app.py`) · all settings in one place |
| `core/` | The AI part: camera loop, YuNet face detection, emotion CNN, tracking, engagement, Coach |
| `web/` | The Flask dashboard: Python modules, `templates/` (HTML), `static/` (CSS, JS, fonts, icons) |
| `translations/` | Texts in English, Kurdish (Sorani) and Malay |
| `models/` | The 14 trained model files, the Haar face detector, `labels.json` |
| `training/` | Training and evaluation scripts + the first evaluation reports (training history) |
| `data/` | The SQLite databases (git-ignored, only `README.md` is shared) |
| `results/` | Measured results and evidence for Chapter 4 (unchanged) |
| `docs/` | Design documents and README screenshots |
| `tests/` | Automated tests |
| `tools/` | Measurement, report and helper scripts |
| `scripts/` | Double-click launchers (`.bat`) |
| `archive/` | Files no longer used by the dashboard (kept, not deleted) |
| `test_videos/` | Optional video files used instead of a camera (stays here: saved camera choices point to it) |
| `instance/` | Flask's private folder (login cookie key) - never shared |
| `dataset/`, `venv/`, `fer2013.zip` | Not moved (dataset and virtual environment are never touched) |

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

## Inline CSS / JavaScript moved into `web/static/`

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
