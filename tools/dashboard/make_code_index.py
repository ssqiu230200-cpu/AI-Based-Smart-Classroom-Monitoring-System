# ============================================================
# SMART CLASSROOM - "Where is it?" index for the presentation (v1.4.0)
#
# Writes the last chapter of CODE_TOUR.md: every important button, AI algorithm, formula, dataset, model, database
# table and role rule with its EXACT file and line. The lines are looked up in the code each time, so they are never
# typed by hand: run this again after changing code.
#   python tools\dashboard\make_code_index.py            (writes CODE_TOUR.md)
#   python tools\dashboard\make_code_index.py --check    (only says whether the index is up to date; used by the tests)
# ============================================================

import os
import re
import sys

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOUR = os.path.join(PROJECT, "CODE_TOUR.md")
START = "<!-- INDEX START (made by tools/dashboard/make_code_index.py - do not edit by hand) -->"
END = "<!-- INDEX END -->"

LM, LMJ = "templates/live_monitor.html", "static/js/live_monitor.js"

# (what they point at, [(file, text to find), ...]) - the text must exist, else the tool stops
SECTIONS = [
    ("Dashboard buttons (button in the page → what it does in the browser → what the server does)", [
        ("Sign in", [("templates/login.html", 'type="submit">{{ t("login.sign_in")'), ("app.py", "def login():")]),
        ("Log out", [("templates/base.html", "logout-btn"), ("app.py", "def logout():")]),
        ("Start session / Stop session", [(LM, 'id="session-btn"'), (LMJ, '$("session-btn").addEventListener'), ("app.py", "def _session_action(")]),
        ("Start a lesson (window)", [(LM, 'id="class-dialog"'), (LMJ, '$("class-form").addEventListener'), ("app.py", "def _session_action(")]),
        ("Activity (Lecture / Group / Quiz / Video)", [(LM, 'id="activity"'), (LMJ, '$("activity").addEventListener'), ("app.py", "def api_activity(")]),
        ("Share class with admin / Stop sharing", [(LM, 'id="share-btn"'), (LMJ, "function renderShare("), ("app.py", "def api_share(")]),
        ("Presenting", [(LM, 'id="presenting-btn"'), (LMJ, "function setPresenting(")]),
        ("Hide labels", [(LM, 'id="labels-btn"'), (LMJ, '$("labels-btn").addEventListener'), ("app.py", "def api_labels(")]),
        ("Full screen", [(LM, 'id="fullscreen-btn"'), (LMJ, "function toggleFullscreen(")]),
        ("Pause capture", [(LM, 'id="capture-pause"'), (LMJ, '$("capture-pause").addEventListener'), ("app.py", "def api_capture_pause(")]),
        ("Ask now · F9", [(LM, 'id="aic-ask"'), ("static/js/common.js", 'event.key === "F9"'), ("app.py", "def api_coach(action)")]),
        ("Useful / Not useful (AI Coach tip)", [(LMJ, "function aicTip("), ("core/ai_coach.py", "def feedback(")]),
        ("Export CSV (Records)", [("templates/records.html", 't("records.export_csv")'), ("app.py", "def records_csv("), ("web/lesson_report.py", "def records_csv(")]),
        ("Export as PDF", [("templates/lesson_report.html", 'id="export-pdf"'), ("static/js/lesson_report.js", "window.print()")]),
        ("Yes, correct / No, wrong (Review)", [("templates/review.html", 't("capture.yes_correct")'), ("web/capture_pages.py", "def api_capture_review(")]),
        ("Save changes (Settings)", [("templates/settings.html", 'id="save-button"'), ("static/js/settings.js", '$("save-button").addEventListener'), ("app.py", "def api_settings(")]),
        ("Change password", [("templates/settings.html", 'id="password-form"'), ("app.py", "def api_change_password(")]),
        ("Check camera", [("templates/_setup_camera.html", 'id="check-camera"'), ("app.py", "def api_camera_setup_check(")]),
        ("LAN mode switch + QR code", [("templates/system_health.html", 'id="lan-switch"'), ("app.py", "def api_lan("), ("web/phone.py", "def qr_svg(")]),
    ]),
    ("Head of Department (role “Administrator”)", [
        ("Watch Live Class (mode of the Live Monitor)", [("templates/department_weekly.html", 'id="watch-live"'), (LM, 'id="head-modes"'), (LMJ, "function renderWatch("), ("app.py", "def live():")]),
        ("Watching: the same numbers, view only", [("app.py", "def api_live("), ("static/css/common.css", "body.watch-only")]),
        ("Stop sharing hides the lesson", [("app.py", "def not_shared_view("), ("core/engine.py", "def snapshot_template(")]),
        ("The same camera picture for everybody", [("app.py", "def video_feed("), ("app.py", "def mjpeg_stream("), ("core/engine.py", "def wait_for_jpeg(")]),
        ("Which lessons are available by themselves", [("web/hod_live.py", "def may_share_by_itself("), ("config.py", "AUTO_SHARE_WITH_HEAD =")]),
        ("“Head of Department is viewing” (teacher)", [(LM, 'id="hod-viewing"'), ("web/hod_live.py", "def viewing(")]),
        ("Open My Camera (laptop only)", [("templates/department_weekly.html", 'id="my-camera"'), (LM, 'id="my-camera"'), ("app.py", "def live():")]),
        ("On a phone: no camera, no Start / Stop", [("app.py", "LAPTOP_ONLY_FOR_ADMIN ="), ("app.py", "def admin_controls_only_on_laptop(")]),
        ("Add teacher / Add class", [("templates/manage_teachers.html", 'id="user-form"'), ("app.py", "def api_add_user("), ("app.py", "def api_add_class(")]),
        ("Capture allowed (per class)", [("templates/manage_teachers.html", "data-class-capture"), ("app.py", "def api_capture_class(")]),
        ("Edit teacher (name, email, classes)", [("templates/manage_teachers.html", 'data-edit-user="'), ("static/js/manage_teachers.js", "function fillEdit("),
                                                 ("app.py", "def api_edit_user(")]),
        ("Assign / remove an existing class", [("templates/manage_teachers.html", 'id="assign-form"'), ("app.py", "def api_class_teacher("),
                                               ("database/db.py", "def assign_class(")]),
        ("Edit class (code, name, room)", [("templates/manage_teachers.html", 'id="class-edit-form"'), ("app.py", "def api_edit_class(")]),
        ("Delete account (history kept)", [("templates/manage_teachers.html", 'data-delete-user="'), ("app.py", "def api_delete_user("),
                                           ("database/db.py", "def delete_account(")]),
        ("Several teachers per class (class_teachers)", [("database/migrations.py", "def _step_4("), ("database/db.py", "def list_classes(")]),
        ("Clear message when the sign-in ended", [("app.py", "SIGNED_OUT_TEXT ="), ("static/js/manage_teachers.js", "async function post(")]),
        ("iPad / iPhone email characters", [("static/js/email_field.js", "function normalEmail("), ("database/db.py", "def normal_email(")]),
        ("Department weekly report", [("templates/department_weekly.html", 'id="department-weekly"'), ("web/weekly.py", "def department_weekly(")]),
    ]),
    ("Who may do what (roles)", [
        ("The three roles", [("database/db.py", "ROLES = [")]),
        ("First page after login, per role", [("app.py", "def home_for(")]),
        ("Must be signed in / must be admin", [("app.py", "def login_required("), ("app.py", "def admin_required(")]),
        ("A teacher sees only their own data", [("app.py", "def own_teacher_id(")]),
        ("A Viewer cannot change anything", [("app.py", "def viewers_only_look(")]),
        ("Only the lesson's teacher controls it", [("app.py", "def controls_running_lesson(")]),
        ("Menu items per role", [("templates/base.html", 'id="sidebar-nav"')]),
    ]),
    ("AI and algorithms", [
        ("Camera loop (the main AI loop)", [("core/engine.py", "def _run_camera(")]),
        ("Face detection (YuNet)", [("models/detector.py", "def detect("), ("models/yunet_fast.py", "class FastYuNet")]),
        ("Small faces at the back (tiles)", [("models/detector.py", "def _detect_tiles(")]),
        ("Emotion model (my CNNs)", [("models/classifier.py", "def predict("), ("config.py", "LIVE_MODEL_SET =")]),
        ("CNN layers", [("training/train_model_v2.py", "Conv2D(32"), ("training/train_model_v6arch.py", "SE_RATIO =")]),
        ("Mixing the two models by head turn", [("models/classifier.py", "def v3_weight(")]),
        ("Anonymous IDs (tracking)", [("core/tracker.py", "def _update_strong(")]),
        ("Head direction", [("core/head_pose.py", "def head_angles(")]),
        ("Dark / blurred faces are skipped", [("core/quality.py", "def face_quality(")]),
        ("Alert rule", [("core/engagement.py", "class AlertMonitor"), ("config.py", "ALERT_THRESHOLD =")]),
        ("Instant banner rule", [("core/instant_feedback.py", "class InstantFeedback")]),
        ("Learning states", [("core/learning_states.py", "def conditions(")]),
        ("AI Coach (every 30 s)", [("core/ai_coach.py", "def _build("), ("core/ai_coach.py", "def choose(")]),
        ("F9 answer", [("core/f9_answer.py", "def build(")]),
        ("Capture rule (2 of 3 reads)", [("core/capture.py", "def _update_reads(")]),
        ("Capture gates (consent)", [("web/capture_service.py", "def plan_for_lesson("), ("web/capture_store.py", "def capture_allowed(")]),
    ]),
    ("Formulas", [
        ("Class engagement % = (High × 1 + Medium × 0.5) / total × 100", [("core/engagement.py", "# (High x 1 + Medium x 0.5) / total x 100")]),
        ("Low-engagement share % = Low / total × 100", [("core/engagement.py", "# Low / total x 100")]),
        ("Emotion → High / Medium / Low", [("models/labels.json", '"engagement"'), ("core/engagement.py", "ENGAGEMENT_MAP =")]),
        ("Smoothing (EMA)", [("core/engagement.py", "def ema_update(")]),
        ("Temperature scaling", [("models/classifier.py", "def temper(")]),
        ("Emotion bias", [("models/classifier.py", "def class_bias(")]),
        ("Good / Watch / Act", [("core/coach.py", "def level_for(")]),
        ("SUS score", [("web/evaluation.py", "def sus_score(")]),
    ]),
    ("Models, datasets and training", [
        ("The 14 model files", [("models/README.md", "14 trained model files")]),
        ("Emotion order and levels", [("models/labels.json", '"labels"')]),
        ("Datasets (counts, sources, licences)", [("dataset/README.md", "# My datasets"), ("results/datasets.json", '"FER2013"')]),
        ("Training of v3 / v6b (live models)", [("training/train_model_v3.py", "# SMART CLASSROOM - CNN V3"), ("training/train_model_v6b.py", "ANGRY_WEIGHT =")]),
        ("Training logs, curves, comparisons", [("results/model_v6b/comparison.md", "## Accuracy")]),
        ("First evaluation (accuracy, F1)", [("evaluation/evaluate_model.py", "classification_report(")]),
    ]),
    ("Saving and security", [
        ("Each second is saved", [("web/history.py", "class SessionSaver"), ("database/db.py", "def add_record(")]),
        ("What happens at Stop", [("web/history.py", 'elif event == "session_stopped"')]),
        ("Password hashing (bcrypt)", [("web/passwords.py", "def hash_password(")]),
        ("Lock after wrong passwords", [("web/security.py", "class LoginLimiter")]),
        ("Photo encryption", [("web/capture_crypto.py", "def encrypt(")]),
        ("Deletion after 7 days", [("web/capture_store.py", "def cleanup(")]),
        ("Audit log (hash chain)", [("web/capture_store.py", "def verify_audit_log(")]),
        ("Languages, right to left", [("web/i18n.py", "def t("), ("static/css/rtl.css", "")]),
    ]),
]


# v1.4.2: the 12 parts of the presentation -> folder + the file and line to open first.
# A place with text None links the whole file (for data files such as .json and .md).
AREAS = [
    ("1. CNN models and emotion recognition", "`models/`",
     [("models/README.md", "14 trained model files"), ("models/classifier.py", "def predict("), ("config.py", "LIVE_MODEL_SET =")]),
    ("2. Training scripts and training results", "`training/` + `results/model_v3` … `results/model_v6b`",
     [("training/README.md", "# training"), ("training/train_model_v6b.py", "ANGRY_WEIGHT ="),
      ("results/how_i_trained.md", "# How I trained"), ("results/model_v6b/comparison.md", "## Accuracy")]),
    ("3. Datasets: FER2013, FER+, RAF-DB, KDEF", "`dataset/` (local only) + `tools/prepare_*.py`",
     [("dataset/README.md", "# My datasets"), ("tools/datasets/prepare_ferplus.py", "def read_fer2013("),
      ("tools/datasets/prepare_raf_db.py", "def main("), ("tools/datasets/prepare_kdef.py", "def read_names("), ("results/datasets.json", '"FER2013"')]),
    ("4. Camera, YuNet and face tracking", "`core/` (engine group) + `models/detector.py`",
     [("core/camera_reader.py", "class LatestFrameReader"), ("core/engine.py", "def _run_camera("),
      ("models/detector.py", "def detect("), ("models/yunet_fast.py", "class FastYuNet"), ("core/tracker.py", "def _update_strong(")]),
    ("5. Engagement algorithm and formulas", "`core/engagement.py` (engagement group)",
     [("core/engagement.py", "ENGAGEMENT_MAP ="), ("core/engagement.py", "# (High x 1 + Medium x 0.5) / total x 100"),
      ("core/engagement.py", "class AlertMonitor"), ("config.py", "ALERT_THRESHOLD =")]),
    ("6. AI Teaching Coach", "`core/ai_coach.py` (Coach group) + `core/tips.json`",
     [("core/ai_coach.py", "def _build("), ("core/coach.py", "def level_for("), ("core/tips.json", None),
      ("core/ai_assistant.py", "def provider_status(")]),
    ("7. Smart Capture and lecturer feedback", "`core/capture.py` + `web/capture_pages.py` (capture groups)",
     [("core/capture.py", "def _update_reads("), ("web/capture_service.py", "def plan_for_lesson("),
      ("templates/review.html", "The lecturer answers"), ("web/capture_pages.py", "def api_capture_review("),
      ("core/calibration.py", "def candidate_limits("), ("core/ai_coach.py", "def feedback(")]),
    ("8. SQLite database, tables and privacy", "`database/` (code) + `data/` (the .db file)",
     [("database/db.py", "never images, video or face data"), ("database/db.py", "def init_db("),
      ("database/migrations.py", "PRAGMA user_version"), ("web/capture_crypto.py", "def encrypt("),
      ("app.py", "def privacy_page(")]),
    ("9. Dashboard HTML, CSS and JavaScript", "`templates/` + `static/css/` + `static/js/` (one name per page)",
     [("templates/base.html", "Layout of every page"), ("templates/live_monitor.html", 'id="session-btn"'),
      ("static/css/common.css", "Dashboard style"), ("static/js/common.js", "shared by all dashboard pages")]),
    ("10. Teacher and Admin functionality", "`app.py` (routes) + `web/hod_live.py`, `web/weekly.py`",
     [("database/db.py", "ROLES = ["), ("app.py", "def home_for("), ("app.py", "def admin_required("),
      ("app.py", "def manage():"), ("app.py", "def department_weekly_page("), ("web/hod_live.py", "def may_share_by_itself(")]),
    ("11. English, Kurdish and Malay translations", "`translations/` + `web/i18n.py`",
     [("translations/en.json", None), ("translations/ckb.json", None), ("translations/ms.json", None),
      ("web/i18n.py", "def t("), ("tools/translations/build_translations.py", "def main("), ("static/css/rtl.css", "")]),
    ("12. Testing and evaluation", "`tests/` + `evaluation/` + `results/` + `tools/speed/benchmark_fps.py`",
     [("tests/test_engagement.py", "class TestMapping"), ("evaluation/evaluate_model.py", "classification_report("),
      ("tools/speed/benchmark_fps.py", "def main("), ("web/evaluation.py", "def sus_score("),
      ("results/chapter4_results.md", "# Chapter 4")]),
]


def line_of(path, text):
    """The first line of the file that contains the text (1 = first line)."""
    with open(os.path.join(PROJECT, path), encoding="utf-8-sig") as f:
        for number, line in enumerate(f, 1):
            if text in line:
                return number
    raise SystemExit(f"make_code_index: '{text}' was not found in {path} - correct the list in this tool.")


def link(path, text):
    if text is None:                                # a whole data file (no line)
        return f"[`{path}`]({path})"
    number = line_of(path, text)
    return f"[`{path}:{number}`]({path}#L{number})"


def tables():
    """Every CREATE TABLE of the project with its line."""
    found = []
    for path in ("database/db.py", "database/migrations.py", "web/capture_store.py"):
        with open(os.path.join(PROJECT, path), encoding="utf-8-sig") as f:
            for number, line in enumerate(f, 1):
                name = re.search(r"CREATE TABLE IF NOT EXISTS (\w+)", line)
                if name:
                    found.append((name.group(1), path, number))
    return sorted(found)


def build():
    out = [START, "", "## 10. Where is it? (exact file and line)", "",
           "In VS Code press **Ctrl+P**, type for example `app.py:120` and Enter. Ctrl+click on a name goes to its",
           "definition. The lines below are looked up in the code by `tools/dashboard/make_code_index.py`; run it again after a change."]
    out += ["", "### The 12 parts of my presentation (folder → first file and line to open)", "",
            "| Part | Folder | Start here |", "|---|---|---|"]
    out += [f"| {part} | {folder} | {' · '.join(link(*place) for place in places)} |" for part, folder, places in AREAS]
    for title, rows in SECTIONS:
        out += ["", f"### {title}", "", "| They point at | Open |", "|---|---|"]
        out += [f"| {what} | {' → '.join(link(*place) for place in places)} |" for what, places in rows]
    all_tables = tables()
    out += ["", f"### Database tables ({len(all_tables)})", "", "| Table | Made in |", "|---|---|"]
    out += [f"| `{name}` | [`{path}:{number}`]({path}#L{number}) |" for name, path, number in all_tables]
    return "\n".join(out + ["", END])


def main():
    with open(TOUR, encoding="utf-8", newline="") as f:
        raw = f.read()
    text = raw.replace("\r\n", "\n")
    head = text.split(START)[0].rstrip() + "\n\n"
    new = head + build() + "\n"
    if "--check" in sys.argv:
        print("up to date" if new == text else "CODE_TOUR.md is old: run  python tools\\dashboard\\make_code_index.py")
        return int(new != text)
    with open(TOUR, "w", encoding="utf-8", newline="") as f:
        f.write(new.replace("\n", "\r\n") if "\r\n" in raw else new)
    print("CODE_TOUR.md updated")
    return 0


if __name__ == "__main__":
    sys.exit(main())
