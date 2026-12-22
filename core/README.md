# core/ - the AI part (runs while a lesson is on)

In VS Code each main file has an arrow: its helper files are folded under it.

| Part | Main file | Helpers (folded under it) |
|---|---|---|
| Camera, YuNet faces, face tracking | `engine.py` (`_run_camera` = the main AI loop) | `camera_reader.py` (reads the camera), `camera_check.py` (Check camera), `tracker.py` (anonymous IDs S01, S02 ...), `head_pose.py`, `quality.py` (dark / blurred faces), `intervals.py` (one record per second), `demo.py` (simulated class) |
| Emotion → engagement, formulas, alerts | `engagement.py` (`ENGAGEMENT_MAP`, class engagement %, low share %, `AlertMonitor`) | `learning_states.py`, `explain.py` (the reason of an alert), `instant_feedback.py` |
| AI Teaching Coach | `ai_coach.py` (tip every 30 s, Useful / Not useful) | `coach.py` (Good / Watch / Act), `advisor.py` (offline rules), `ai_assistant.py` + `ai_prompts.py` (online AI: numbers only), `f9_answer.py`, `lesson_summary.py`, `tips.json` |
| Smart Capture (critical emotions) | `capture.py` (when to capture, 2 of 3 reads) | `capture_rules.py` (the rules), `calibration.py` (learns from the lecturer's Yes / No) |
| AI Model supervisor (Health page) | `model_supervisor.py` | |

The CNN itself and YuNet are loaded in `models/classifier.py` and `models/detector.py` (+ `models/yunet_fast.py`).
Nothing in this folder writes a picture to disk: frames live in memory only.
