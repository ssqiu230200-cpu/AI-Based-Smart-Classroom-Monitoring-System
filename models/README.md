# models

The 14 trained model files (13 emotion CNN files + the YuNet face detector), the Haar face detector and
`labels.json` (emotion order = training order: angry, disgust, fear, happy, neutral, sad, surprise).

Live system (config.py `LIVE_MODEL_SET`): v3 + v6b tuned; fallback v3 + v6arch. The model files are git-ignored
(never published) and must never be retrained, renamed or changed: `tests/test_model_intelligence.py` checks all
14 SHA-256 checksums.
