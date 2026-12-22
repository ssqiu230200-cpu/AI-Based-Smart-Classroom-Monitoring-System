# web/ - the dashboard's back end (helpers used by the routes in app.py)

`app.py` (project folder) has every page address and every button's `/api/...` route, the sign-in
(`login`, `login_required`, `admin_required`) and the roles. This folder has the helpers it calls.

| Part | Main file | Helpers (folded under it in VS Code) |
|---|---|---|
| Smart Capture + privacy of the photos | `capture_pages.py` (Review captures, Accepted cases) | `capture_service.py` (the 3 consent gates), `capture_store.py` (database part, deletion after 7 days, audit log), `capture_crypto.py` (encryption), `capture_reports.py` |
| Security and sign-in | `security.py` (cookie key, wrong-password lock, CSRF, browser rules) | `passwords.py` (bcrypt) |
| Records and reports | `lesson_report.py` (Records page, lesson report) | `reports.py`, `weekly.py`, `history.py` (saves each second, numbers only) |
| Head of Department | `hod_live.py` (Watch Live Class) | |
| Languages | `i18n.py` (English, Kurdish, Malay; right to left) | |
| AI Model page | `model_page.py` | `model_intelligence.py`, `model_playground.py` |
| Evaluation (Chapter 4 and 5) | `evaluation.py` (SUS, real-class check) | `observer_eval.py`, `observation_quality.py` |
| Phone / LAN, online | `phone.py` (LAN address, QR code) | `online.py` |
| System Health | `health.py` | `diagnostics.py` |
| Other | `feedback.py` (Report a problem), `setup_page.py` (Setup tab) | |
