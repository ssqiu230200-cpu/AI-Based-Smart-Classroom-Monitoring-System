# templates/ (HTML) and static/ (CSS, JavaScript) - the dashboard pages

One name per page: `templates/live_monitor.html` + `static/js/live_monitor.js` (+ `static/css/<page>.css` if the page
has its own style). Shared by every page: `base.html` (sidebar), `static/css/common.css`, `theme.css`, `gold.css`
(purple and gold), `phone.css` (phones), `rtl.css` (Kurdish, right to left), `static/js/common.js`.

| Page | HTML | JavaScript |
|---|---|---|
| Login | `login.html` | `email_field.js` (iPad / iPhone email characters) |
| Live Monitor (camera, students, charts, Coach) | `live_monitor.html` | `live_monitor.js` |
| Watch Live Class (Head of Department) | `live_class.html` | `live_class.js` |
| Alerts | `alerts.html` | `alerts.js` |
| Records + lesson report | `records.html`, `lesson_report.html` | `records.js`, `lesson_report.js` |
| Weekly reports | `my_weekly.html`, `department_weekly.html`, `weekly_print.html` | `weekly_print.js` |
| Settings & Help | `settings.html` | `settings.js`, `settings_reports.js` |
| Manage teachers and classes (admin) | `manage_teachers.html` | `manage_teachers.js`, `email_field.js` |
| Smart Capture review | `review.html`, `accepted.html`, `capture_unlock.html` | `review.js` |
| Privacy, student notice | `privacy.html`, `student_notice.html`, `_privacy_modes.html` | |
| AI Model | `ai_model.html` | `ai_model.js`, `ai_model_tabs.js`, `ai_model_playground.js` |
| Setup (model + camera) | `setup.html`, `_setup_camera.html` | `setup.js`, `setup_camera.js` |
| System Health | `system_health.html` | `system_health.js` |
| Evaluation (SUS, observer) | `evaluation.html`, `observer.html`, `sus_print.html` | `evaluation.js`, `observer.js` |
