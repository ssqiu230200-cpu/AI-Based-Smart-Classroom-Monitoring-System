# tools/ - scripts run by hand (measurements, reports, data preparation). The dashboard does not need them.

v1.4.4: the 87 scripts are in one folder per topic (before: all in tools\ itself).

| Folder | What is inside | Examples |
|---|---|---|
| `camera/` | Camera and face-detection tests, the simulated classroom | `camera_test.py`, `check_camera.py`, `synthetic_classroom.py`, `tracking_test.py`, `tiled_detection_test.py` |
| `speed/` | FPS and latency (Chapter 4) | `benchmark_fps.py`, `cnn_timing.py`, `page_timing.py`, `lan_speed_test.py` |
| `models/` | CNN comparisons, ONNX export, Grad-CAM, model report | `v6b_compare.py`, `final_candidates.py`, `export_onnx.py`, `gradcam.py`, `model_report.py` |
| `datasets/` | Preparing and counting FER2013, FER+, RAF-DB, KDEF | `prepare_ferplus.py`, `prepare_raf_db.py`, `prepare_kdef.py`, `dataset_counts.py` |
| `evaluation/` | Alert and engagement tests, Chapter 4 report, screenshots | `alert_test.py`, `engagement_eval.py`, `chapter4_charts.py`, `take_screenshots.py` |
| `dashboard/` | Browser tests (laptop + phone / iPad), online start, code index, icons | `manage_teachers_e2e.py`, `two_devices_test.py`, `make_code_index.py`, `start_online.py` |
| `database/` | Backup, upgrade, accounts | `backup_database.py`, `migrate_database.py`, `create_user.py`, `open_database_copy.bat` |
| `translations/` | Adding and building the 3 languages | `build_translations.py`, `add_v143_texts.py`, `check_english_left.py` |

Run from the project folder, e.g.  `venv\Scripts\python.exe tools\speed\benchmark_fps.py`
