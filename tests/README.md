# tests/ - automated tests (102 files, about 1,140 tests)

Run all:  `venv\Scripts\python.exe -m unittest discover -s tests -t .`   One file:  `python -m unittest tests.test_engagement -v`

In VS Code one main test per part has an arrow; the other tests of that part are folded under it:

| Part | Main test |
|---|---|
| Camera, YuNet, tracking, speed | `test_engine.py` |
| Engagement formulas and alerts | `test_engagement.py` |
| AI Teaching Coach | `test_ai_coach.py` |
| Smart Capture and privacy | `test_capture_flow.py` |
| CNN models, AI Model page | `test_model_page.py` |
| Database safety and migrations | `test_database_safety.py` |
| Sign-in, roles, LAN / phone, Head of Department | `test_login.py` |
| Languages | `test_i18n.py` |
| Manage teachers and classes | `test_manage_classes.py` |
