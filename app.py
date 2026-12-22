# ============================================================
# SMART CLASSROOM - Teacher dashboard (Flask web app)
#
#   python app.py           camera / video / demo as chosen in Settings (default: camera 0)
#   python app.py --demo    simulated classroom (no camera, no model)
#
# Then open http://localhost:5000 in the browser.
# ============================================================

import argparse
import json
import os
import socket
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import (Flask, Response, abort, flash, g, jsonify, redirect, render_template, request, session,
                   url_for)
from flask.sessions import SecureCookieSessionInterface

import config
from core import capture_rules
from core.engagement import EMOTIONS, ENGAGEMENT_MAP
from web import capture_pages, capture_service, capture_store, hod_live, i18n, lesson_report, online, phone
from database import db, instance_lock
from web.feedback import PROBLEM_TEXT, PROBLEMS, SEVERITIES, check_feedback, tips_for
from web.evaluation import (SUS_QUESTIONS, alert_periods_in_minutes, compare, parse_minutes, real_checks_csv,
                            sus_csv, sus_grade, sus_score, to_csv)
from web.history import SessionSaver, alerts_report, lesson_summary_for, session_label
from web.observer_eval import evaluate as evaluate_observers
from web.model_page import login_facts
from web.model_page import (classifier_name, get_classifier as get_model_classifier, page_data as model_page_data,
                            try_model)
from web import model_playground as playground
from web.reports import weekly_csv, weekly_report
from web.security import (FORM_EXPIRED, SECURITY_HEADERS, check_csrf, csrf_token, login_limiter,
                          password_problem, secret_key)

class TunnelAwareSessions(SecureCookieSessionInterface):
    """The login cookie gets the Secure flag (https only) for visitors through the tunnel. Flask writes the
    login cookie after the after_request functions, so the rule must be here. The laptop keeps plain http."""

    def get_cookie_secure(self, app):
        return super().get_cookie_secure(app) or bool(g.get("remote"))


app = Flask(__name__, template_folder="templates", static_folder="static")
app.session_interface = TunnelAwareSessions()
app.secret_key = secret_key()                             # random, kept in instance/ (not in the code)
app.permanent_session_lifetime = timedelta(hours=config.REMEMBER_ME_HOURS)  # how long "Remember me" lasts
# The login cookie: not readable by JavaScript, not sent from other websites, HTTPS-only when turned on
app.config.update(
    SESSION_COOKIE_NAME=config.SESSION_COOKIE_NAME,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=config.SESSION_COOKIE_SECURE,
    MAX_CONTENT_LENGTH=1024 * 1024,                       # no request may be bigger than 1 MB
)
# Always use the newest page templates
app.config["TEMPLATES_AUTO_RELOAD"] = True
# Speed (Part 3): the browser keeps CSS / JS / icons for a week instead of asking again on every page.
# Still always the newest file: every address gets the file's date (?v=...), so a changed file = a new address.
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = config.STATIC_CACHE_SECONDS


@app.url_defaults
def static_file_version(endpoint, values):
    """url_for('static', filename='css/common.css') -> /static/css/common.css?v=<file date>."""
    if endpoint == "static" and "filename" in values and "v" not in values and config.STATIC_CACHE_SECONDS:
        try:
            values["v"] = int(os.stat(os.path.join(app.static_folder, values["filename"])).st_mtime)
        except OSError:
            pass


def get_engine():
    """The running engine: CameraEngine (camera / video file) or DemoEngine. Set in main()."""
    return app.config["ENGINE"]


# ---------------- login helpers ----------------

SIGNED_OUT_TEXT = "Your sign-in has ended. Please sign in again - nothing was saved."


def login_required(view):
    """Put @login_required above a page: visitors who are not logged in go to the login page.
    For data addresses (/api/..., /video_feed, /reports/...) they get error 401 instead."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if g.user is None:
            if request.path.startswith(("/api/", "/video_feed", "/reports/")):
                # v1.4.3: also a sentence for the page (before, a button showed an empty message: the
                # Manage page on an iPad after 30 minutes without activity looked as if nothing happened)
                return jsonify({"error": "not logged in", "ok": False, "signed_out": True,
                                "message": SIGNED_OUT_TEXT}), 401
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapper


def admin_required(view):
    """Only the administrator (head of department) may use this page or address."""
    @wraps(view)
    @login_required
    def wrapper(*args, **kwargs):
        if not db.is_admin(g.user):
            abort(403)
        return view(*args, **kwargs)
    return wrapper


def own_teacher_id():
    """A teacher sees only their own data (their id); the administrator and a viewer see everything (None)."""
    return None if db.is_admin(g.user) or db.is_viewer(g.user) else g.user["id"]


VIEWER_ALLOWED_POSTS = ("/logout", "/language", "/api/model/try",    # nothing is changed by these
                        "/api/model/playground/sample", "/api/model/playground/stress")
VIEWER_TEXT = "View only: this account can look at the dashboard but cannot change anything."


@app.before_request
def local_network_only():
    """The dashboard is for this laptop and (with ALLOW_PHONE_ACCESS) phones on the same local network.
    A request from an internet address is refused, even if the laptop were reachable from outside."""
    # Through the tunnel (from the internet): only when ONLINE_MODE is on (web/online.py)
    g.remote = online.is_remote(request)
    if g.remote and not config.ONLINE_MODE:
        abort(403)
    # (no address at all = a request made inside Python, e.g. in a test - not from any network)
    if request.remote_addr is not None and not phone.is_local(request.remote_addr):
        abort(403)
    # v1.3.1: LAN mode switched OFF while the server still listens on the network -> other devices are refused at
    # once (their next request; open video streams stop within a second), not only after the next start
    if not g.remote and not from_this_laptop() and app.config.get("LAN_ALLOWED") is False:
        abort(403)


def from_this_laptop():
    """v1.3.1: True when the request comes from the laptop that runs the dashboard (127.x / ::1 and not through the
    internet tunnel). A phone or another computer on the Wi-Fi is "another device"."""
    address = request.remote_addr
    if g.get("remote"):
        return False
    return address is None or address.startswith("127.") or address == "::1"


@app.before_request
def read_capture_switch():
    """Every request reads the head of department's capture switch from the database, so every user
    (also a teacher who is already signed in) sees a change at the next page refresh."""
    apply_capture_switch()


@app.before_request
def load_logged_in_user():
    """Runs before every request: finds out who is logged in (or None).
    Without "Remember me", a teacher is signed out after IDLE_TIMEOUT_MINUTES without activity; with it, after
    REMEMBER_ME_HOURS from the sign-in (a fixed end, not extended by using the dashboard)."""
    user_id = session.get("user_id")
    g.user = db.get_user(user_id) if user_id else None
    if db.is_deleted(g.user):                  # v1.4.3: account deleted -> every open sign-in ends at once
        session.clear()
        g.user = None
    if g.user is None:
        return
    now = time.time()
    if not session.permanent and now - session.get("last_seen", now) > config.IDLE_TIMEOUT_MINUTES * 60:
        session.clear()
        g.user = None
        flash(f"You were signed out after {config.IDLE_TIMEOUT_MINUTES} minutes without activity.")
        return
    if session.permanent and now > session.get("remember_until", 0):
        session.clear()
        g.user = None
        flash(f"Your remembered sign-in ended after {config.REMEMBER_ME_HOURS} hours. Please sign in again.")
        return
    session["last_seen"] = now


@app.before_request
def viewers_only_look():
    """A Viewer account (e.g. the supervisor online) can open the pages but every change is refused here,
    on the server: no start/stop, no settings, no Coach buttons, no saving (not only hidden on the page)."""
    if db.is_viewer(g.get("user")) and request.method == "POST" and request.path not in VIEWER_ALLOWED_POSTS:
        text = i18n.translate(VIEWER_TEXT, g.get("lang") or i18n.normal_lang(request.cookies.get("lang")))
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "message": VIEWER_TEXT}), 403      # translated by translate_api_answers
        return render_template("error.html", text=text, code=403), 403


@app.after_request
def secure_cookies_online(response):
    """Internet visitors come over https (the tunnel): their other cookies ("lang") get the Secure flag too
    (never sent over plain http), and the browser is told to use https only (HSTS). The laptop keeps http.
    (The login cookie itself: TunnelAwareSessions above.)"""
    if g.get("remote"):
        cookies = response.headers.getlist("Set-Cookie")
        if cookies:
            response.headers.remove("Set-Cookie")
            for cookie in cookies:
                response.headers.add("Set-Cookie", cookie if "; Secure" in cookie else cookie + "; Secure")
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


# v1.3.1: the head of department may teach on the laptop that runs the dashboard (its camera, Start / Stop), but from a
# phone or another computer only WATCHES. Refused here on the server (not only hidden buttons) and logged.
# v1.4.3: the same for EVERY account - a teacher on an iPad or phone opens their dashboard, classes and reports, but
# the laptop's camera (Start / Stop / Pause / camera settings) is controlled only on the laptop itself.
LAPTOP_ONLY_FOR_ADMIN = ("/api/capture/pause", "/api/session/start", "/api/session/stop", "/api/camera/source", "/api/camera/test",
                         "/api/camera/setup-check")
ADMIN_OTHER_DEVICE_TEXT = ("On another device the Head of Department can only watch. Start, stop and the camera work "
                           "only on the laptop that runs the dashboard.")
CAMERA_OTHER_DEVICE_TEXT = "The camera can be changed only on the laptop that runs the dashboard."
TEACHER_OTHER_DEVICE_TEXT = ("On another device you can open your dashboard, classes and reports. Start, stop and the "
                             "camera work only on the laptop that runs the dashboard.")
REFUSED_LOG_NAME = "refused_remote_control.log"


def log_refused_control():
    """One line per refused request (time, account number, address, request) next to the database - no names, no
    pictures. Kept on the laptop (git-ignored data folder)."""
    line = (f"{time.strftime('%Y-%m-%d %H:%M:%S')}  user {g.user['id']}  from {request.remote_addr}  "
            f"{request.method} {request.path}\n")
    print("Refused (another device):", line.strip())
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(config.DATABASE_PATH)), REFUSED_LOG_NAME), "a",
                  encoding="utf-8") as log:
            log.write(line)
    except OSError:
        pass


@app.before_request
def admin_controls_only_on_laptop():
    user = g.get("user")
    if request.method == "POST" and request.path in LAPTOP_ONLY_FOR_ADMIN and user is not None and not from_this_laptop():
        log_refused_control()
        text = ADMIN_OTHER_DEVICE_TEXT if db.is_admin(user) else TEACHER_OTHER_DEVICE_TEXT
        return jsonify({"ok": False, "message": text}), 403


LANG_COOKIE_DAYS = 365          # the "lang" cookie (essential: it only remembers the language) lasts one year


@app.before_request
def choose_language():
    """English, Kurdish Sorani (ckb) or Bahasa Melayu (ms) for this request (web/i18n.py).
    Signed in: the language saved in the account. Before login: the "lang" cookie. Else English."""
    saved = g.user["language"] if g.user is not None and "language" in g.user.keys() else None
    g.lang = i18n.normal_lang(saved if saved in i18n.LANGUAGES else request.cookies.get("lang"))


def set_lang_cookie(response, lang):
    response.set_cookie("lang", lang, max_age=LANG_COOKIE_DAYS * 24 * 3600, samesite="Lax", httponly=True,
                        secure=config.SESSION_COOKIE_SECURE)
    return response


@app.after_request
def keep_lang_cookie(response):
    """After login the account decides; the cookie follows it, so the Login page keeps the language too."""
    lang = g.get("lang")
    if g.get("user") is not None and lang and request.cookies.get("lang") != lang:
        set_lang_cookie(response, lang)
    return response


@app.route("/language", methods=["POST"])
def choose_language_form():
    """The English · کوردی · Bahasa Melayu buttons (Login page). Saves the cookie, and the account if signed in."""
    lang = request.form.get("lang")
    if lang not in i18n.LANGUAGES:
        lang = i18n.DEFAULT
    if g.user is not None:
        db.set_language(g.user["id"], lang)
    g.lang = lang                       # so keep_lang_cookie() does not put back the old language
    next_page = request.form.get("next", "")
    target = next_page if next_page.startswith("/") and not next_page.startswith("//") else url_for("login")
    return set_lang_cookie(redirect(target), lang)


def page_t(key, **values):
    """t() for the templates: the text in the language of this request."""
    return i18n.t(key, g.get("lang", i18n.DEFAULT), **values)


def page_tr(english):
    """tr() for the templates: an English text from the code (a camera name, a tip, a date ...)
    in the language of this request."""
    return i18n.translate(english, g.get("lang", i18n.DEFAULT))


@app.after_request
def translate_api_answers(response):
    """Every /api/ answer in the teacher's language: messages, advice, Coach tips, summaries,
    error texts (web/i18n.py localize). The numbers and the data names stay as they are."""
    lang = g.get("lang", i18n.DEFAULT)
    if lang != i18n.DEFAULT and response.is_json and request.path.startswith("/api/"):
        fields = i18n.TEXT_FIELDS | g.get("extra_text_fields", set())
        response.set_data(app.json.dumps(i18n.localize(response.get_json(), lang, fields)))
    return response


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(500)
def error_page(error):
    """Errors in the teacher's language (a small page, or JSON for /api/ addresses)."""
    code = getattr(error, "code", 500)
    keys = {403: "common.you_do_not_have_permission_to", 404: "common.page_not_found"}
    if code == 400 and getattr(error, "description", "") == FORM_EXPIRED:
        text = page_tr(FORM_EXPIRED)
    else:
        text = page_t(keys.get(code, "common.something_went_wrong_please_try_again"))
    if request.path.startswith(("/api/", "/video_feed", "/reports/")):
        return jsonify({"ok": False, "message": str(text)}), code
    return render_template("error.html", text=text, code=code), code


@app.before_request
def protect_posts():
    """Every POST must prove it comes from our own pages:
    - API buttons send a special header (other websites cannot add it)
    - normal forms (login, logout) carry a hidden CSRF token"""
    if request.method != "POST":
        return
    if request.path.startswith("/api/"):
        if request.headers.get("X-Requested-With") != "fetch":
            abort(403)
    elif not (app.config.get("TESTING") and not app.config.get("CHECK_CSRF_IN_TESTS")):
        check_csrf()


@app.after_request
def security_headers(response):
    """Browser security rules on every page; logged-in pages are never kept in the browser cache."""
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    if g.get("user") is not None and response.mimetype == "text/html":
        response.headers["Cache-Control"] = "no-store"
    return response


@app.context_processor
def sidebar_values():
    """Values every page template can use (sidebar badge, demo flag, admin menu, model labels,
    form token, cookie notice, default password warning)."""
    engine = app.config.get("ENGINE")
    user = g.get("user")
    return {"active_alerts": engine.active_alert_count() if engine else 0,
            "demo_mode": bool(engine and engine.is_demo),
            "is_admin": db.is_admin(user),
            # head of department: feedback reports still marked "New" (orange badge on Settings & Help)
            "new_feedback": db.count_feedback()["New"] if db.is_admin(user) else 0,
            # v1.4.0: a head of department on a phone / other computer only watches (no "Open My Camera" there)
            "admin_on_laptop": db.is_admin(user) and from_this_laptop(),
            "is_viewer": db.is_viewer(user),         # read-only account: buttons that change things are hidden
            "remote_viewer": bool(g.get("remote")),  # opened through the tunnel (internet)
            "model_labels": {"labels": EMOTIONS, "levels": ENGAGEMENT_MAP},
            "csrf_token": csrf_token,
            "show_cookie_notice": request.cookies.get("cookie_notice") != "ok",
            "coach_enabled": config.COACH and config.AI_ASSISTANT,   # Coach tips, pop-ups and F9 on the screen
            "ai_assistant": config.AI_ASSISTANT,                     # the AI teaching assistant panel and advice
            "ai_coach_panel": config.AI_COACH_PANEL,                 # Job 3: the always-on AI Coach panel
            "model_page": config.MODEL_PAGE,
            "demo_enabled": config.DEMO_MODE,
            "config_evaluation_page": config.EVALUATION_PAGE,
            # Languages: {{ t("live.start_session") }} in templates, window.I18N in JavaScript,
            # {{ tr(text) }} for English texts from the code, page titles and the login headline
            "t": page_t,
            "tr": page_tr,
            "title_html": i18n.title_html,
            "glow_html": i18n.glow_html,
            "bdi_ltr": i18n.bdi_ltr,
            "lang": g.get("lang", i18n.DEFAULT),
            "text_dir": i18n.text_dir(g.get("lang", i18n.DEFAULT)),
            "languages": i18n.LANGUAGES,
            "i18n_js": {"lang": g.get("lang", i18n.DEFAULT), "dir": i18n.text_dir(g.get("lang", i18n.DEFAULT)),
                        "texts": i18n.js_texts(g.get("lang", i18n.DEFAULT))},
            "default_password": default_password_banner(user),
            # Critical emotion capture: "Review captures" link + badge (not for Viewer accounts)
            **capture_sidebar(user),
            # ... and the privacy texts: True = the pages say that critical face photos are kept (max 7 days)
            "capture_privacy": capture_rules.is_enabled(),
            # {mode} in the privacy texts (both modes are always explained): the key of the current mode text
            "privacy_mode": privacy_mode(engine),
            "badge_text": BADGE_TEXT[privacy_mode(engine)]}


def default_password_banner(user):
    """The yellow "default password" banner: config.SHOW_DEFAULT_PASSWORD_BANNER (hidden in the portable edition)."""
    return bool(config.SHOW_DEFAULT_PASSWORD_BANNER and user and db.uses_default_password(user))


def privacy_mode(engine):
    """Which mode the privacy texts name as "Current mode" (4 states):
      admin switch off                                   -> Standard — no images
      on, no lesson running                              -> Lecturer review: available
      on, a lesson running that does not use it / paused -> Standard — no images (this lesson)
      on, a lesson running that uses it                  -> Lecturer review: on"""
    if not capture_rules.is_enabled():
        return "privacy.mode_standard"
    if engine is None or not engine.running or engine.is_demo:
        return "privacy.mode_available"
    if not db.class_capture_allowed(engine.session_meta.get("class_id")):
        return "privacy.mode_standard_class"            # the head of department did not allow this class
    if engine.capture_watcher.active and not engine.capture_watcher.paused:
        return "privacy.mode_critical_on"
    return "privacy.mode_standard_lesson"


# The short one-line text of the sidebar badge for each mode
BADGE_TEXT = {"privacy.mode_standard": "privacy.badge_no_images", "privacy.mode_standard_lesson": "privacy.badge_no_images",
              "privacy.mode_standard_class": "privacy.badge_no_images",
              "privacy.mode_available": "privacy.badge_available", "privacy.mode_critical_on": "privacy.badge_on"}


def apply_capture_switch():
    """Critical emotion capture on/off: the switch saved on Settings & Help (head of department) is used;
    if it was never used, config.CAPTURE_CRITICAL (False) stays."""
    saved = db.get_capture_switch()
    if saved is not None:
        config.CAPTURE_CRITICAL = saved


def capture_sidebar(user):
    """Sidebar values for the capture feature. Feature off: capture_nav False (the sidebar is as before)."""
    show = bool(user) and capture_rules.is_enabled() and not db.is_viewer(user)
    pending = 0
    if show:
        pending = capture_store.count_by_status(teacher_id=None if db.is_admin(user) else user["id"])["pending"]
    return {"capture_nav": show, "capture_pending": pending}


# ---------------- pages ----------------

@app.route("/")
def index():
    return redirect(home_for(g.user) if g.user else url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(home_for(g.user))

    error = None
    if request.method == "POST":
        # v1.4.3: the same clean-up as the page (iPad / iPhone keyboards: look-alike digits, invisible marks)
        email = db.normal_email(request.form.get("email", ""))[:120]
        password = request.form.get("password", "")
        # 2026-11-24: no role choice any more - the role is the one stored in the account (users table,
        # the same table the "Manage teachers" page creates and edits)
        # Through the tunnel everyone arrives from 127.0.0.1: use their real address (marked "(online)")
        # for the wrong-password limit and the sign-in log, so they never lock out the laptop
        address = online.visitor_address(request)
        locked = login_limiter.seconds_locked(email, address)
        user = None if locked else db.check_login(email, password)

        if not locked and not db.valid_email(email):
            user, error = None, BAD_EMAIL_TEXT                   # not a password guess: not counted, not logged
        elif locked:
            error = (f"Too many wrong passwords. For your security, sign-in is paused for "
                     f"{max(1, round(locked / 60))} minute(s).")
        elif user is None:
            login_limiter.failed(email, address)
            db.add_login_event(email, False, address)
            error = "Wrong email or password. Please try again."      # same message: does not reveal which was wrong
        else:
            login_limiter.succeeded(email)
            db.add_login_event(email, True, address)
            session.clear()                                  # new session after login (no session fixation)
            session["user_id"] = user["id"]
            session["last_seen"] = time.time()
            session.permanent = bool(request.form.get("remember"))
            if session.permanent:                            # "Remember me on this computer": 12 hours, then sign in
                session["remember_until"] = time.time() + config.REMEMBER_ME_HOURS * 3600
            # The language chosen on the Login page is saved in the account
            chosen = request.cookies.get("lang")
            if chosen in i18n.LANGUAGES and chosen != user["language"]:
                db.set_language(user["id"], chosen)
            next_page = request.args.get("next", "")
            # Only follow links inside this website; otherwise the dashboard of the account's stored role
            return redirect(next_page if next_page.startswith("/") and not next_page.startswith("//")
                            else home_for(user))

    return render_template("login.html", error=error, email=db.normal_email(request.form.get("email", ""))[:120],
                           forgot=request.args.get("forgot"), facts=login_facts())


BAD_EMAIL_TEXT = ("This is not a valid email address. Type it with English letters and numbers "
                  "(for example name@university.edu) and try again.")


def home_for(user):
    """The first page after login, from the role stored in the account:
    Teacher -> Live Monitor (start a class); Administrator (head of department) -> Department weekly report;
    Viewer (read-only) -> Records."""
    if db.is_admin(user):
        return url_for("department_weekly_page")
    if db.is_viewer(user):
        return url_for("records")
    return url_for("live")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.")
    return redirect(url_for("login"))


@app.route("/live")
@login_required
def live():
    # v1.4.0: the head of department has two modes on this page: ?mode=watch ("Watch Live Class", view only) and
    # ?mode=camera ("Open My Camera", own lesson, only on the laptop that runs the dashboard). Changing the mode only
    # changes the view - it never starts or stops a lesson. Other devices always watch.
    engine = get_engine()
    head_mode = None
    if db.is_admin(g.user):
        head_mode = request.args.get("mode") if request.args.get("mode") in ("watch", "camera") else "watch"
        if not from_this_laptop():
            head_mode = "watch"
    return render_template("live_monitor.html", page="live", class_name=engine.class_name,
                           # "Share class with admin" button: only a teacher shares (not the admin, not the viewer)
                           share=not (db.is_viewer(g.user) or db.is_admin(g.user)),
                           activities=config.ACTIVITIES, activity=engine.activity,
                           presenting_switch=config.PRESENTING_SWITCH,
                           capture_on=capture_rules.is_enabled() and not engine.is_demo,
                           # the lesson checkbox can be ticked only if "Students were informed" is ticked
                           # (the Start dialog asks /api/students-informed again every time it opens)
                           students_informed=db.students_informed_for(g.user), head_mode=head_mode)


@app.route("/api/students-informed", methods=["GET", "POST"])
@login_required
def api_students_informed():
    """The user's own "Students were informed" switch - the same one as on Settings & Help, also shown in
    the Start lesson dialog. GET = the current value (read every time the dialog opens), POST = change it."""
    if request.method == "POST":
        db.set_students_informed(g.user["id"], bool((request.get_json(silent=True) or {}).get("on")))
    return jsonify({"ok": True, "informed": db.students_informed_for(g.user),
                    "capture_available": capture_rules.is_enabled() and not get_engine().is_demo})


@app.route("/alerts")
@login_required
def alerts():
    return render_template("alerts.html", page="alerts", capture_on=capture_rules.is_enabled())


# ---------------- Records + AI Teaching Assistant report (Part 1 D/E/F) ----------------

def records_filters():
    """Date range, class and emotion from the address (?from=2026-11-01&to=...&class=2&emotion=sad)."""
    def day(name):
        try:
            return datetime.strptime(request.args.get(name, ""), "%Y-%m-%d").date()
        except ValueError:
            return None
    emotion = request.args.get("emotion")
    return {"start": day("from"), "end": day("to"), "class_id": request.args.get("class", type=int),
            "emotion": emotion if emotion in EMOTIONS else None}


@app.route("/records")
@login_required
def records():
    """All lessons (a teacher: only their own). The head of department also sees the weekly overview."""
    filters = records_filters()
    rows = lesson_report.lesson_rows(own_teacher_id(), **filters)
    return render_template("records.html", page="records", rows=rows, filters=filters,
                           classes=db.list_classes(own_teacher_id()), emotions=EMOTIONS,
                           query=request.query_string.decode())


@app.route("/records/my-week")
@login_required
def my_weekly_page():
    """Teacher: "My weekly summary" (own classes only). Export as PDF = the browser's print window."""
    if db.is_viewer(g.user):
        abort(403)
    from web import weekly
    return render_template("my_weekly.html", page="records", report=weekly.my_weekly(g.user["id"], request.args.get("week")))


@app.route("/records/department-week")
@admin_required
def department_weekly_page():
    """Head of department: "Department weekly report" - all classes, made automatically (no ranking)."""
    from web import weekly
    return render_template("department_weekly.html", page="records",
                           report=weekly.department_weekly(request.args.get("week")))


@app.route("/health")
@admin_required
def health_page():
    """Health page (head of department only): laptop, camera, speed, model, database, backup, LAN mode
    and the AI Model Supervisor. The numbers come from /api/health every 5 s.
    (2026-11-25: restored exactly as before Fix 7; also linked from the Setup tab.)"""
    from web import health
    demo_lessons = len(db.list_sessions(limit=100000)) if config.PRESENTATION_DATABASE else None
    return render_template("system_health.html", page="health", lan=health.lan_info(),
                           refresh_seconds=config.HEALTH_REFRESH_SECONDS, demo_lessons=demo_lessons)


# ---------------- v1.3.0 presentation day: Head of Department live view (view only) ----------------
@app.route("/hod/live")
@admin_required
def hod_live_page():
    """Head of Department "Watch Live Class": without ?session the running classes to choose from ("No live class
    right now" when there is none); with ?session=ID that lesson VIEW ONLY, as the teacher sees it on the Live
    Monitor - the same camera picture (/video_feed, made once by the laptop) and the same numbers (web/hod_live.py)."""
    session_id = request.args.get("session", type=int)
    if session_id is None:              # v1.4.0: one page fewer - "Watch Live Class" is a mode of the Live Monitor
        return redirect(url_for("live", mode="watch"))
    return render_template("live_class.html", page="hod_live", session_id=session_id,
                           levels=ENGAGEMENT_MAP, emotions=EMOTIONS)


@app.route("/api/hod/live")
@admin_required
def api_hod_live():
    """Without ?session: the running classes. With ?session=ID: that lesson's class numbers (view only); the
    teacher's Live Monitor then shows "Head of Department is viewing"."""
    engine = get_engine()
    running = running_lesson_id(engine)
    wanted = request.args.get("session", type=int)
    if wanted is None:
        data = {"classes": hod_live.running_classes(engine, running)}
    else:
        data = hod_live.view_data(engine, running, wanted)
        if data["running"]:
            hod_live.seen(wanted, g.user["id"])
            data["activity_label"] = page_tr(config.ACTIVITIES.get(data["activity"], data["activity"] or ""))
    response = jsonify(data)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/api/hod/leave", methods=["POST"])
@admin_required
def api_hod_leave():
    """The HoD page was closed: the teacher's "viewing" notice disappears at once."""
    hod_live.left((request.get_json(silent=True) or {}).get("session"), g.user["id"])
    return jsonify({"ok": True})


@app.route("/api/presentation/clear", methods=["POST"])
@admin_required
def api_presentation_clear():
    """"Delete demo data": every lesson of the portable PRESENTATION database (accounts and settings stay).
    Never on the original project's database; never while a lesson runs; needs {"confirm": "DELETE"}."""
    if not config.PRESENTATION_DATABASE:
        abort(403)
    if get_engine().running:
        return jsonify({"ok": False, "message": page_t("health.demo_running")}), 409
    if (request.get_json(silent=True) or {}).get("confirm") != "DELETE":
        return jsonify({"ok": False, "message": page_t("health.demo_not_confirmed")}), 400
    deleted = db.clear_lessons()
    return jsonify({"ok": True, "lessons": deleted, "message": page_t("health.demo_deleted", n=deleted)})


@app.route("/api/health")
@admin_required
def api_health():
    from web import health
    return jsonify(health.health_numbers(get_engine()))


@app.route("/api/lan", methods=["POST"])
@admin_required
def api_lan():
    """LAN mode switch (head of department). Saved now, used at the NEXT start of the dashboard."""
    on = bool((request.get_json(silent=True) or {}).get("on"))
    db.save_lan_mode(on)
    # v1.3.1: OFF takes effect at once (other devices are refused from their next request); ON needs a restart
    # when the server does not listen on the network yet
    if app.config.get("LAN_LISTENING"):           # only when the server listens on the network at all
        app.config["LAN_ALLOWED"] = on
    return jsonify({"ok": True, "on": on, "restart_needed": on and not app.config.get("LAN_LISTENING")})


@app.route("/records.csv")
@login_required
def records_csv():
    """The Records table as CSV: numbers only (no photo, no student)."""
    rows = lesson_report.records_csv(lesson_report.lesson_rows(own_teacher_id(), **records_filters()), page_tr)
    text = ("﻿" if g.lang != i18n.DEFAULT else "") + rows
    return Response(text, mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=records.csv"})


@app.route("/report/<int:session_id>")
@login_required
def lesson_report_page(session_id):
    """The AI Teaching Assistant report of one finished lesson (opened after Stop and from Records)."""
    report = lesson_report.build_report(session_id, own_teacher_id())
    if report is None:
        abort(404)
    return render_template("lesson_report.html", page="records", report=report,
                           config_negative_pct=config.NEGATIVE_MOMENT_PCT, pattern_lessons=config.REPORT_PATTERN_LESSONS)


@app.route("/api/instant/mute", methods=["POST"])
@login_required
def api_instant_mute():
    """'Mute for this lesson' / 'Unmute' on the instant banner (Live Monitor)."""
    if not controls_running_lesson(get_engine()):
        return refuse_other_lesson()
    muted = bool((request.get_json(silent=True) or {}).get("muted", True))
    get_engine().instant_mute(muted)
    return jsonify({"ok": True, "muted": muted})


# Choices shown on the Settings page
CAMERAS = [(0, "Camera 0 · built-in webcam"), (1, "Camera 1 · USB camera"), (2, "Camera 2"), (3, "Camera 3")]
TRIGGER_TIMES = [(30, "30 seconds"), (60, "60 seconds (recommended)"), (90, "90 seconds"), (120, "2 minutes")]


def camera_choices():
    """Cameras + video files in test_videos/ + demo mode (for the Settings dropdown)."""
    from core.engine import list_video_files
    choices = [(str(index), label) for index, label in CAMERAS]
    choices += [(path, f"Video file · {os.path.basename(path)}") for path in list_video_files()]
    if config.DEMO_MODE:                     # demo is offered only when switched on in config.py
        choices.append(("demo", "Demo mode · simulated classroom"))
    return choices


@app.route("/settings")
@login_required
def settings():
    # "Open on your phone": the laptop address + a QR code (only when ALLOW_PHONE_ACCESS is on)
    # v1.4.0: also while LAN mode is really running, so the teacher can show the QR code from their own account
    phone_access = config.ALLOW_PHONE_ACCESS or bool(app.config.get("LAN_LISTENING") and app.config.get("LAN_ALLOWED"))
    phone_url = phone.dashboard_url() if phone_access else None
    # "Online link": only while start_online.bat runs (link + Copy button + QR code)
    online_link = online.current_link()
    return render_template("settings.html", page="settings", settings=db.get_settings(),
                           defaults=db.DEFAULT_SETTINGS, cameras=camera_choices(), trigger_times=TRIGGER_TIMES,
                           problems=PROBLEMS, severities=SEVERITIES, phone_access=phone_access,
                           phone_url=phone_url, phone_qr=phone.qr_svg(phone_url) if phone_url else None,
                           started_online=online.started_online(), online_link=online_link,
                           online_qr=phone.qr_svg(online_link) if online_link else None,
                           # "Critical emotion capture" card: the head of department always sees it (with the
                           # on/off switch); teachers / viewer only while it is switched on
                           capture_shown=config.CAPTURE_CRITICAL or db.is_admin(g.user),
                           capture_on_now=config.CAPTURE_CRITICAL, capture_off_reason=capture_rules.off_reason(),
                           capture=db.get_capture_settings(), capture_limits=capture_rules.LIMITS,
                           capture_defaults=capture_rules.DEFAULT_CAPTURE_SETTINGS,
                           capture_priority=capture_store.get_priority(), capture_kb=capture_rules.KB_PER_PHOTO,
                           never_capture=capture_rules.NEVER_CAPTURE, capture_default_priority=capture_rules.priority(),
                           capture_status_line=capture_status_line(),
                           my_students_informed=db.students_informed_for(g.user),
                           # "Classes" section (head of department only): per-class "Capture allowed"
                           capture_classes=db.list_classes() if db.is_admin(g.user) else [],
                           # "Learns from the lecturer" (upgrade Step C, head of department, only when switched on)
                           calibration=capture_store.calibration_overview()
                           if config.FEEDBACK_CALIBRATION and db.is_admin(g.user) else None)


def capture_status_line():
    """The card's one status line: pending review, accepted (own lessons; head of department: all),
    and the times of the last / next automatic clean-up (local time)."""
    counts = capture_store.count_by_status(teacher_id=own_teacher_id())
    last = capture_store.last_cleanup()
    last_time = next_time = None
    if last:
        ran = datetime.strptime(last["ran_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone()
        # numbers only (2026-11-07 17:40): the same in every language, no English month names
        last_time = ran.strftime("%Y-%m-%d %H:%M")
        next_time = (ran + timedelta(hours=capture_service.CLEANUP_EVERY_HOURS)).strftime("%Y-%m-%d %H:%M")
    return {"pending": counts["pending"], "accepted": counts["accepted"], "last": last_time, "next": next_time}


@app.route("/api/capture/settings", methods=["POST"])
@admin_required
def api_capture_settings():
    """Head of department: save the critical emotion capture settings (teachers can only look)."""
    if not config.CAPTURE_CRITICAL:
        abort(404)
    data = request.get_json(silent=True) or {}
    settings, error = capture_rules.check_capture_settings(data)
    levels = None
    if error is None and "priority" in data:          # which emotions are critical (saved in emotion_priority)
        levels, error = capture_rules.check_priority(data["priority"])
    if error:
        return jsonify({"ok": False, "message": error}), 400
    db.save_capture_settings(settings)
    if levels:
        capture_store.set_priority(levels, g.user["id"])
    return jsonify({"ok": True, "message": "Capture settings saved.", "settings": settings})


@app.route("/api/capture/calibration/reset", methods=["POST"])
@admin_required
def api_capture_calibration_reset():
    """Head of department: every learned confidence limit goes back to the normal setting (logged)."""
    if not config.CAPTURE_CRITICAL or not config.FEEDBACK_CALIBRATION:
        abort(404)
    capture_store.reset_calibration(g.user["id"], online.visitor_address(request))
    return jsonify({"ok": True, "message": "Learned limits reset to the normal setting."})


@app.route("/api/capture/switch", methods=["POST"])
@admin_required
def api_capture_switch():
    """Head of department: switch the critical emotion capture on or off (saved, works at once;
    a running lesson keeps its plan, but nothing more is saved while it is off)."""
    on = bool((request.get_json(silent=True) or {}).get("on"))
    db.save_capture_switch(on)
    config.CAPTURE_CRITICAL = on
    # Every change is logged (who, when, from where) in the append-only audit log
    capture_store.add_audit(None, g.user["id"], "switch_on" if on else "switch_off", online.visitor_address(request))
    return jsonify({"ok": True, "on": on, "message": "Critical emotion capture is on." if on
                    else "Critical emotion capture is off."})


@app.route("/api/capture/class/<int:class_id>", methods=["POST"])
@admin_required
def api_capture_class(class_id):
    """Head of department: "Capture allowed" for one class (Settings & Help card + Manage, the same setting).
    Switch off the classes whose students did not agree. Every change is logged (who, when, which class)."""
    allowed = bool((request.get_json(silent=True) or {}).get("allowed"))
    if not db.set_class_capture_allowed(class_id, allowed):
        abort(404)
    capture_store.add_audit(None, g.user["id"], "class_on" if allowed else "class_off",
                            online.visitor_address(request), class_id=class_id)
    engine = get_engine()
    if not allowed and engine.running and engine.session_meta.get("class_id") == class_id:
        engine.capture_watcher.reset(None)          # this class's running lesson stops capturing at once
    return jsonify({"ok": True, "allowed": allowed, "message": "Saved."})


@app.route("/api/capture/pause", methods=["POST"])
@login_required
def api_capture_pause():
    """Live Monitor "Pause capture" / "Resume capture": the lecturer of the running lesson or the head of department."""
    engine = get_engine()
    if not capture_rules.is_enabled() or not engine.running or not engine.capture_watcher.active:
        return jsonify({"ok": False, "message": "No lesson is capturing now."}), 400
    if not db.is_admin(g.user) and engine.session_meta.get("teacher_id") != g.user["id"]:
        abort(403)
    engine.capture_watcher.set_paused((request.get_json(silent=True) or {}).get("paused"))
    return jsonify({"ok": True, "paused": engine.capture_watcher.paused})


@app.route("/api/capture/audit/check", methods=["POST"])
@admin_required
def api_capture_audit_check():
    """Head of department: "Check audit log" - recalculates the hash chain of the capture audit log."""
    if not config.CAPTURE_CRITICAL:
        abort(404)
    result = capture_store.verify_audit_log()
    if result["ok"]:
        message = f"Audit log OK: {result['checked']} entries checked, nothing was changed."
    else:
        message = f"Audit log CHANGED at entry {result['bad_id']}: someone edited the database outside the dashboard."
    return jsonify({**result, "message": message})


@app.route("/api/online/link")
@login_required
def api_online_link():
    """The online link for the Settings card (it appears about 10 s after the dashboard has started)."""
    link = online.current_link()
    return jsonify({"link": link, "qr": phone.qr_svg(link) if link else None})


@app.route("/manage")
@admin_required
def manage():
    """Administrator: add teachers and classes; v1.4.3: edit / delete accounts, assign classes (several teachers
    per class, several classes per teacher). Everything is read from SQLite at every visit - nothing is fixed."""
    logins = [{"time": datetime.fromtimestamp(e["time"]).strftime("%d %b %H:%M"), "email": e["email"],
               "success": bool(e["success"]), "address": e["address"]} for e in db.recent_login_events()]
    classes = db.list_classes()
    by_id = {c["id"]: c for c in classes}
    classes_of = {}                                       # teacher id -> the classes they may teach
    for class_id, teacher_id in db.class_teacher_links():         # (read once more below for the Edit window)
        if class_id in by_id:
            classes_of.setdefault(teacher_id, []).append(by_id[class_id])
    links = db.class_teacher_links()
    assigned = {class_id for class_id, _ in links}
    users = db.list_users()
    # for the Edit window (manage_teachers.js): names, emails, roles, classes, assignments - no passwords
    manage_data = {"users": [{k: u[k] for k in ("id", "name", "email", "role")} for u in users],
                   "classes": [{k: c[k] for k in ("id", "course_code", "course_name", "room")} for c in classes],
                   "links": links}
    return render_template("manage_teachers.html", page="manage", users=users, classes=classes,
                           classes_of=classes_of, unassigned=[c for c in classes if c["id"] not in assigned],
                           manage_data=manage_data,
                           roles=db.ROLES, logins=logins,
                           capture_on=capture_rules.is_enabled())   # per-class "Capture allowed" switches


# ---------------- camera / video / demo source ----------------

def parse_source(value):
    """'0' -> 0 (camera), 'demo' -> 'demo', 'test_videos/x.mp4' -> that path (only files in test_videos/)."""
    from core.engine import list_video_files
    value = str(value).strip()
    if value.isdigit() and int(value) in dict(CAMERAS):
        return int(value)
    if value == "demo" or value in list_video_files():
        return value
    return None


def switch_source(source):
    """Uses a camera, a video file or demo mode from now on. Swaps the engine when needed
    (demo <-> camera); the AI model is loaded only once and then kept."""
    engine = get_engine()
    if source != "demo" and db.in_demo_database():
        # Real lessons must never be saved in the demo database (and demo never in the real one)
        raise ValueError("The dashboard is running in demo mode. Close the demo window and start "
                         "start_camera.bat to use a camera or video.")
    if source == "demo":
        if engine.is_demo:
            return engine
        from core.demo import DemoEngine
        new = DemoEngine()
    elif not engine.is_demo:
        engine.set_source(source)
        return engine
    else:
        new = app.config.get("CAMERA_ENGINE")
        if new is None:
            from core.engine import CameraEngine
            new = app.config["CAMERA_ENGINE"] = CameraEngine(source)
        new.set_source(source)

    was_running = engine.running
    engine.stop_session()
    # Real lessons are saved; demo switched on from the camera page is NOT saved (testing only)
    new.listener = None if new.is_demo and not db.in_demo_database() else app.config.get("SAVER")
    new.session_meta = dict(engine.session_meta)
    new.class_name = engine.class_name
    new.show_labels = engine.show_labels
    new.apply_settings(threshold=engine.alert_monitor.threshold,
                       trigger_seconds=engine.alert_monitor.trigger_seconds, sound=engine.alert_sound,
                       discreet=engine.discreet)
    new.set_activity(engine.activity)
    new.suggestions.lang = engine.suggestions.lang
    if not new.is_demo:
        app.config["CAMERA_ENGINE"] = new
    app.config["ENGINE"] = new
    if was_running:
        new.start_session()
    return new


def apply_settings_to_engine(engine, settings):
    """Makes the running system use the settings at once (no restart needed)."""
    engine.apply_settings(threshold=settings["threshold"], trigger_seconds=settings["trigger_seconds"],
                          sound=settings["sound"], discreet=settings.get("discreet", config.DISCREET_MESSAGES))
    current = "demo" if engine.is_demo else engine.source
    if settings["camera_source"] != current:
        switch_source(settings["camera_source"])


def check_settings(data):
    """Checks the values sent by the Settings page. Returns (settings, error message or None)."""
    try:
        settings = {
            "threshold": int(data["threshold"]),
            "trigger_seconds": int(data["trigger_seconds"]),
            "sound": bool(data["sound"]),
            "camera_source": parse_source(data["camera_source"]),
            "discreet": bool(data.get("discreet", config.DISCREET_MESSAGES)),
            # each user's own value (web/db.students_informed_for)
            "students_informed": bool(data.get("students_informed", db.students_informed_for(g.get("user")))),
        }
    except (KeyError, TypeError, ValueError):
        return None, "Some settings are missing or not numbers."
    if not 5 <= settings["threshold"] <= 60:
        return None, "The threshold must be between 5% and 60%."
    if settings["trigger_seconds"] not in dict(TRIGGER_TIMES):
        return None, "Choose 30 seconds, 1 minute or 2 minutes."
    if settings["camera_source"] is None:
        return None, "Unknown camera or video."
    return settings, None


@app.route("/api/settings", methods=["POST"])
@login_required
def api_settings():
    """Save changes: alert + camera settings, and the teacher's name/email."""
    data = request.get_json(silent=True) or {}
    settings, error = check_settings(data)
    if error is None and not from_this_laptop() \
            and settings["camera_source"] != db.get_settings()["camera_source"]:
        log_refused_control()             # v1.4.0: a phone never switches the laptop's camera (also not in Settings)
        return jsonify({"ok": False, "message": CAMERA_OTHER_DEVICE_TEXT}), 403
    name = str(data.get("name", "")).strip()
    email = str(data.get("email", "")).strip()
    if error is None and not (1 <= len(name) <= 60):
        error = "Please enter your name (max 60 characters)."
    if error is None and ("@" not in email or len(email) > 120):
        error = "Please enter a valid email address."
    if error is None and not db.update_account(g.user["id"], name, email):
        error = "Another account already uses this email."
    if error:
        return jsonify({"ok": False, "message": error}), 400

    if db.in_demo_database() and settings["camera_source"] != "demo":
        return jsonify({"ok": False, "message": "Demo mode is running: keep 'Demo mode' as camera, or close the "
                        "demo window and start start_camera.bat for a camera or video."}), 400
    # "Students were informed" belongs to this user (not shared); the other settings are for everyone
    db.save_settings({key: value for key, value in settings.items() if key != "students_informed"})
    db.set_students_informed(g.user["id"], settings["students_informed"])
    # The dashboard language belongs to the account (and the "lang" cookie follows it)
    language = data.get("language")
    changed_language = language in i18n.LANGUAGES and language != g.lang
    if language in i18n.LANGUAGES:
        db.set_language(g.user["id"], language)
        g.lang = language               # the cookie follows the new language at once
    message = "Settings saved and applied."
    if controls_running_lesson(get_engine()):
        app.config.pop("SETTINGS_WAITING", None)
        try:
            apply_settings_to_engine(get_engine(), settings)
        except Exception as problem:             # e.g. the AI model cannot be loaded
            return jsonify({"ok": False, "message": f"Saved, but could not switch the camera: {problem}"}), 500
    else:
        # Phase 1: another teacher's running lesson keeps its alert / camera settings; the NEWEST saved settings
        # are used at the next Start (not this request's copy, so a later save by anyone is never overwritten)
        app.config["SETTINGS_WAITING"] = True
        message = SETTINGS_LATER_TEXT
    response = jsonify({"ok": True, "message": message, "settings": settings,
                        "reload": changed_language})
    return set_lang_cookie(response, language) if language in i18n.LANGUAGES else response


@app.route("/api/camera/source", methods=["POST"])
@login_required
def api_camera_source():
    """'Use demo mode' / 'Retry' buttons on the Live Monitor when the camera does not work."""
    data = request.get_json(silent=True) or {}
    engine = get_engine()
    if not controls_running_lesson(engine):       # Phase 1: a camera change would restart another teacher's lesson
        return refuse_other_lesson()
    if data.get("retry"):
        if not engine.is_demo:
            engine.set_source(engine.source)          # opens the camera again
        return jsonify({"ok": True})
    source = parse_source(data.get("source"))
    if source is None:
        return jsonify({"ok": False, "message": "Unknown camera or video."}), 400
    if db.in_demo_database() and source != "demo":
        return jsonify({"ok": False, "message": "Close the demo window and start start_camera.bat."}), 400
    settings = db.get_settings()
    settings["camera_source"] = source
    db.save_settings(settings)
    switch_source(source)
    return jsonify({"ok": True})


@app.route("/api/account/password", methods=["POST"])
@login_required
def api_change_password():
    data = request.get_json(silent=True) or {}
    current, new, confirm = data.get("current", ""), data.get("new", ""), data.get("confirm", "")
    if db.check_login(g.user["email"], current) is None:
        message = "Your current password is not correct."
    elif password_problem(new, g.user["email"]):
        message = password_problem(new, g.user["email"])
    elif new != confirm:
        message = "The two new passwords are not the same."
    else:
        db.change_password(g.user["id"], new)
        return jsonify({"ok": True, "message": "Password changed."})
    return jsonify({"ok": False, "message": message}), 400


@app.route("/api/camera/test", methods=["POST"])
@login_required
def api_camera_test():
    """'Test camera' button. Reads one picture in memory and throws it away."""
    engine = get_engine()
    source = parse_source((request.get_json(silent=True) or {}).get("camera_source", 0))
    if source is None:
        return jsonify({"ok": False, "message": "Unknown camera or video."}), 400
    if source == "demo":
        return jsonify({"ok": True, "message": "Demo mode: the simulated classroom is used, no real camera."})
    if engine.running and not engine.is_demo and engine.source == source:
        connected = engine.snapshot()["camera"]["connected"]
        return jsonify({"ok": connected, "message": f"{engine.camera_name} is in use by the running session"
                        + (" and works." if connected else " but sends no pictures.")})
    from core.engine import check_camera
    ok, message = check_camera(source)
    return jsonify({"ok": ok, "message": message})


@app.route("/setup")
@login_required
def setup_page():
    """"Setup" tab (2026-11-24): AI Model + Camera in one tab, with the 4 status essentials (camera, AI model,
    database, last capture) that replaced the System health page. Viewers (read-only) do not set up cameras."""
    if db.is_viewer(g.user):
        abort(403)
    from web import health, setup_page as setup
    engine = get_engine()
    return render_template("setup.html", page="setup", camera_name=engine.camera_name,
                           status=setup.status(engine, own_teacher_id()), model=setup.model_summary(),
                           model_page_on=config.MODEL_PAGE, lan=health.lan_info() if db.is_admin(g.user) else None)


@app.route("/camera-setup")
@login_required
def camera_setup():
    """v1.3.1: the separate "Camera setup" page was removed - the SAME Camera Setup Assistant is the Camera tab of
    Setup. Old links and bookmarks open that tab (a Viewer has no Setup page: the Live Monitor)."""
    if db.is_viewer(g.user):
        return redirect(url_for("live"))
    return redirect(url_for("setup_page") + "#camera")


@app.route("/api/camera/setup-check", methods=["POST"])
@login_required
def api_camera_setup_check():
    """Reads the chosen camera for ~3 s (pictures in memory only, thrown away at once) and returns NUMBERS only:
    faces, face sizes, lighting, blur, FPS + advice keys. Nothing is saved. Teacher and head of department
    (a Viewer cannot POST). Not while a lesson runs - the camera is busy then."""
    engine = get_engine()
    if engine.is_demo:
        return jsonify({"ok": False, "reason": "demo"})
    if engine.running:
        return jsonify({"ok": False, "reason": "lesson_running"})
    from core.camera_check import run_check
    from models.detector import FaceDetector
    from core.engine import camera_free, open_camera
    with camera_free() as free:          # speed plan Step 2: a lesson / Test camera / 2nd tab is using it right now
        if not free:
            return jsonify({"ok": False, "reason": "lesson_running"})
        camera = open_camera(engine.source)
        try:
            if not camera.isOpened():
                return jsonify({"ok": False, "reason": "no_camera"})
            result = run_check(camera, FaceDetector(), getattr(engine, "classifier", None))
        finally:
            camera.release()
    if result["frames"] == 0:
        return jsonify({"ok": False, "reason": "no_camera"})
    return jsonify({"ok": True, **result})


# ---------------- classes + lessons ----------------

@app.route("/api/classes")
@login_required
def api_classes():
    """The classes this user can start a lesson for (administrator: all classes)."""
    classes = db.list_classes(own_teacher_id())
    # capture_allowed: the head of department's per-class consent (the Start window greys the capture box out)
    return jsonify([{"id": c["id"], "label": db.class_label(c), "teacher": c["teacher_name"], "room": c["room"],
                     "capture_allowed": bool(c["capture_allowed"])}
                    for c in classes])


def capture_status(engine, saver):
    """Critical emotion capture on the Live Monitor: only a number, never a photo.
    None while the feature is off (the page then looks exactly as before)."""
    if not capture_rules.is_enabled() or engine.is_demo:
        return None
    lesson_id = saver.session_id if saver else None
    session = db.get_session(lesson_id) if lesson_id else None
    to_review = 0
    if session and own_teacher_id() in (None, session["teacher_id"]):       # own lesson (head of dept: all)
        to_review = capture_store.count_by_status(lesson_id=lesson_id)["pending"]
    # Lesson running without the "Students were informed" tick: nothing is captured (short note)
    informed = bool(engine.session_meta.get("students_informed"))
    may_pause = db.is_admin(g.user) or engine.session_meta.get("teacher_id") == g.user["id"]
    return {"active": engine.capture_watcher.active, "not_informed": engine.running and not informed,
            "to_review": to_review, "paused": engine.capture_watcher.paused,
            # Pause / Resume button: only in a lesson that captures, for its lecturer or the head of department
            "can_pause": bool(engine.running and engine.capture_watcher.active and may_pause and not db.is_viewer(g.user)),
            "mode": privacy_mode(engine), "badge": BADGE_TEXT[privacy_mode(engine)]}    # the mode badge (text keys)


def capture_panel(engine):
    """Part 2: the small capture status panel on Live Monitor - numbers and short reason keys only, never a photo.
    on / off, which gate is OFF (department switch -> class allowed -> chosen for this lesson), captures in this
    lesson + the time of the last one, and why the last critical emotion seen was not captured."""
    meta = engine.session_meta
    if engine.running:
        gate = capture_service.gate_off(capture_rules.is_enabled(), meta.get("class_allowed"),
                                        meta.get("capture_chosen"), engine.is_demo)
    else:
        gate = capture_service.gate_off(capture_rules.is_enabled(), True, True, engine.is_demo)
    watcher = engine.capture_watcher
    status = watcher.status() if engine.running and watcher.active else {"count": 0, "last_capture_time": None,
                                                                        "why_not": None, "error": None,
                                                                        "limit_reached": False}
    why = status["why_not"]
    # 2026-11-24: the panel says ON only when the capture loop really runs: the camera loop is alive, the
    # watcher has a plan, it is not paused, the safety limit is not reached and there is no capture error.
    # Otherwise a short reason is shown (never a silent "ON" that captures nothing).
    error = status["error"] or (capture_service.WORKER.last_error if engine.running and watcher.active else None)
    loop_thread = getattr(engine, "thread", None)
    if engine.running and watcher.active and loop_thread is not None and not loop_thread.is_alive():
        error = "the camera loop stopped"
    loop_ok = engine.running and watcher.active and not watcher.paused and not status["limit_reached"]
    return {"running": engine.running, "on": bool(loop_ok and not error),
            "error": error, "limit_reached": status["limit_reached"],
            "gate_off": gate, "paused": watcher.paused, "count": status["count"],
            "last_time": time.strftime("%H:%M:%S", time.localtime(status["last_capture_time"]))
            if status["last_capture_time"] else None,
            "why": {"emotion": why["emotion"], "reason": why["reason"], "value": why["value"],
                    "clock": time.strftime("%H:%M:%S", time.localtime(why["time"]))} if why else None}


@app.route("/api/live")
@login_required
def api_live():
    """All numbers for the Live Monitor, refreshed by the page every second."""
    engine = get_engine()
    data = engine.snapshot()
    # After Stop: the summary of the lesson that just ended (only the teacher's own lesson)
    data["lesson_summary"] = None
    saver = app.config.get("SAVER")
    if not engine.running and saver and saver.session_id:
        session = db.get_session(saver.session_id)
        if session and own_teacher_id() in (None, session["teacher_id"]):
            data["lesson_summary"] = lesson_summary_for(saver.session_id)
    capture = capture_status(engine, saver)
    if capture is not None:                 # feature off: the answer is exactly as before
        data["capture"] = capture
    data["capture_panel"] = capture_panel(engine)     # Part 2: always (shows which gate is OFF)
    # Phase 1: which lesson is running (a refresh or a second tab finds the same lesson) and whether this user
    # may change it (its teacher or the head of department). Numbers only; the page itself is unchanged.
    data["lesson"] = {"id": running_lesson_id(engine), "may_control": controls_running_lesson(engine)}
    # v1.3.0: "Head of Department is viewing" while a HoD has this lesson open (/hod/live)
    data["shared"] = hod_live.is_shared(engine)       # "Share class with admin" is on
    # v1.4.0 (one Live Monitor, two modes for the head of department): watching a teacher's lesson = view only
    watching = db.is_admin(g.user) and engine.running and not data["lesson"]["may_control"]
    if watching and data["shared"]:
        hod_live.seen(data["lesson"]["id"], g.user["id"])        # the teacher sees "Head of Department is viewing"
    elif watching:
        data = not_shared_view(data)                             # "Stop sharing": nothing of the lesson is sent
    data["hod_viewing"] = hod_live.viewing(running_lesson_id(engine))
    data["watch"] = {"head": db.is_admin(g.user), "own_lesson": data["lesson"]["may_control"] and engine.running,
                     "on_laptop": from_this_laptop(),
                     "teacher": hod_live.teacher_name(engine) if watching and data["shared"] else None}
    response = jsonify(data)
    response.headers["Cache-Control"] = "no-store"
    return response


def not_shared_view(data):
    """What a head of department's Live Monitor gets while a teacher's lesson runs that is NOT shared: the empty
    page of "no lesson" - no picture, no numbers, no students, no messages (the teacher pressed "Stop sharing")."""
    idle = get_engine().snapshot_template()
    return {**idle, "running": False, "not_shared": True, "lesson": {"id": None, "may_control": False},
            "shared": False, "capture_panel": data.get("capture_panel"), "lesson_summary": None}


@app.route("/api/alerts")
@login_required
def api_alerts():
    """Alerts page numbers for one session (?session=ID, default: the newest one).
    A teacher sees only their own lessons."""
    engine = get_engine()
    saver = app.config.get("SAVER")
    report = alerts_report(request.args.get("session", type=int),
                           threshold=engine.alert_monitor.threshold,
                           running_session_id=saver.session_id if saver and engine.running else None,
                           teacher_id=own_teacher_id())
    # For the sidebar badge and the alert sound
    snap = engine.snapshot()
    # The running lesson: show the live suggestions (buttons work) instead of the saved ones
    if report["session"] and report["session"]["running"] and snap["suggestions"]:
        report["suggestions"] = {**snap["suggestions"], "live": True}
    report["live"] = {"active_alert": snap["active_alert"], "sound": snap["settings"]["sound"],
                      "insights": snap["insights"]["recent"]}
    response = jsonify(report)
    response.headers["Cache-Control"] = "no-store"
    return response


# ---------------- session reliability (Phase 1, Dec 2026) ----------------
# One Start / Stop at a time for the whole dashboard (two tabs, two devices, double clicks), always on -
# independent of config.ONE_CAMERA_LOCK (the camera part of the paused speed plan).
SESSION_CONTROL = threading.Lock()
LESSON_RUNNING_TEXT = "A lesson is already running ({name}). Refresh this page to see it - nothing was changed."
OTHER_LESSON_TEXT = "Only the teacher of the running lesson can change it."
LESSON_NOT_SAVED_TEXT = ("The lesson could not be saved in the database, so it was not started. "
                         "Please try again in a moment.")
SETTINGS_LATER_TEXT = ("Settings saved. Another teacher's lesson is running now, so they are used from the next lesson.")


def controls_running_lesson(engine):
    """True if this user may change the running lesson: its own teacher, or the account that started it.
    v1.3.1: the head of department WATCHES a teacher's lesson (Live class) and can no longer change or stop it;
    a lesson the head of department started on the laptop is theirs to stop.
    When no lesson runs, everybody who may use the page may change the (next lesson's) choices."""
    if not engine.running:
        return True
    meta = engine.session_meta or {}
    owner, starter = meta.get("teacher_id"), meta.get("started_by")
    if owner is None and starter is None:   # a lesson without an owner (started by the program itself): as before
        return True
    return g.user["id"] in (owner, starter)


def refuse_other_lesson():
    return jsonify({"ok": False, "message": OTHER_LESSON_TEXT}), 403


@app.route("/api/share", methods=["POST"])
@login_required
def api_share():
    """"Share class with admin" (teacher's Live Monitor): {"on": true/false}. Only while it is on can the head of
    department see this lesson in Live class (numbers + camera picture, view only). Kept in memory with the
    running lesson. v1.4.0: an eligible lesson starts shared (hod_live.may_share_by_itself); this button stops or
    starts it again for this lesson. Nothing is saved or sent anywhere."""
    engine = get_engine()
    if not engine.running:
        return jsonify({"ok": False, "message": "No lesson is running."}), 409
    if not controls_running_lesson(engine):
        return refuse_other_lesson()
    on = bool((request.get_json(silent=True) or {}).get("on"))
    engine.session_meta["shared"] = on
    if not on:
        hod_live.reset()           # the head of department's view closes at once
    return jsonify({"ok": True, "shared": on})


def running_lesson_id(engine):
    saver = app.config.get("SAVER")
    return saver.session_id if saver and engine.running else None


def teacher_language(teacher_id):
    """The dashboard language saved in a teacher's account, else the language of this request."""
    teacher = db.get_user(teacher_id)
    saved = teacher["language"] if teacher is not None and "language" in teacher.keys() else None
    return saved if saved in i18n.LANGUAGES else g.get("lang", i18n.DEFAULT)


@app.route("/api/session/<action>", methods=["POST"])
@login_required
def api_session(action):
    """Start (for one of the teacher's classes) or stop a lesson.
    Phase 1: one Start / Stop at a time; a Start while a lesson runs changes NOTHING of that lesson (class,
    capture, activity, language) and is refused; only the lesson's teacher (v1.3.1: or who started it) can stop it."""
    if action not in ("start", "stop"):
        abort(404)
    with SESSION_CONTROL:
        return _session_action(action)


def _session_action(action):
    engine = get_engine()
    if action == "start" and engine.running:
        return jsonify({"ok": False, "already_running": True, "lesson_id": running_lesson_id(engine),
                        "message": LESSON_RUNNING_TEXT.replace("{name}", engine.class_name)}), 409
    if action == "stop" and not controls_running_lesson(engine):
        return refuse_other_lesson()
    if action == "start":
        if app.config.pop("SETTINGS_WAITING", None):              # saved while another teacher's lesson ran
            apply_settings_to_engine(engine, db.get_settings())
            engine = get_engine()                                 # (a camera change can swap the engine)
        class_id = (request.get_json(silent=True) or {}).get("class_id")
        allowed = db.list_classes(own_teacher_id())
        if class_id is None and len(allowed) == 1:
            class_id = allowed[0]["id"]              # only one class: no need to choose
        chosen = next((c for c in allowed if c["id"] == class_id), None)
        if chosen is None:
            return jsonify({"ok": False, "message": "Please choose one of your classes."}), 400
        activity = (request.get_json(silent=True) or {}).get("activity", engine.activity)
        if activity not in config.ACTIVITIES:
            return jsonify({"ok": False, "message": "Unknown activity."}), 400
        # Ethics: a real lesson starts only after the teacher confirmed the students were informed
        informed = db.students_informed_for(g.user)           # the user's own "Students were informed"
        if config.REQUIRE_STUDENTS_INFORMED and not engine.is_demo and not informed:
            return jsonify({"ok": False, "message": "Please inform the students first (student notice), then tick "
                            "'Students were informed' in Settings & Help."}), 400
        # Critical emotion capture - consent is the head of department's decision: the main switch (the
        # department has written consent) + "Capture allowed" for THIS class. The lecturer only decides to use
        # it ("Capture critical emotions in this lesson"). Anything missing -> None = no capture.
        class_allowed = db.class_capture_allowed(chosen["id"])
        lecturer_chose = (bool((request.get_json(silent=True) or {}).get("capture")) and capture_rules.is_enabled()
                          and class_allowed)
        engine.session_meta = {"teacher_id": chosen["teacher_id"], "class_id": chosen["id"],
                               "students_informed": informed, "capture_chosen": lecturer_chose,
                               "class_allowed": class_allowed, "started_by": g.user["id"]}
        # v1.4.0: eligible lessons are available in the head of department's "Watch Live Class" by themselves
        engine.session_meta["shared"] = hod_live.may_share_by_itself(engine.session_meta, engine.is_demo)
        engine.capture_plan = capture_service.plan_for_lesson(class_allowed, engine.is_demo, lecturer_chose)
        engine.class_name = db.class_label(chosen)
        engine.set_activity(activity)
        # The online AI writes its tips in the teacher's language (their account, else this screen's language)
        engine.suggestions.lang = teacher_language(chosen["teacher_id"])
        engine.start_session()
        # Phase 1: a lesson that could not be saved (database unavailable) is not run "unsaved" - stop it again
        saver = app.config.get("SAVER")
        if saver is not None and engine.listener is saver and saver.session_id is None:
            engine.stop_session()
            return jsonify({"ok": False, "message": LESSON_NOT_SAVED_TEXT}), 503
        # The advisor prefers tips that worked before for this teacher (numbers from earlier lessons)
        engine.coach.working_tips = db.working_tips(chosen["teacher_id"])
        # Job 3: the AI Coach panel prefers this teacher's tips marked 👍 and followed by better engagement
        engine.ai_coach.scores = db.coach_tip_scores(chosen["teacher_id"])
    elif action == "stop":
        engine.stop_session()
        # Part 1 E: Live Monitor opens the lesson report next (the summary is already saved at this point)
        saver = app.config.get("SAVER")
        session_row = db.get_session(saver.session_id) if saver and saver.session_id else None
        if session_row and own_teacher_id() in (None, session_row["teacher_id"]):
            return jsonify({**engine.snapshot(), "report_url": url_for("lesson_report_page", session_id=saver.session_id)})
    return jsonify(engine.snapshot())


@app.route("/api/suggestions/feedback", methods=["POST"])
@login_required
def api_suggestion_feedback():
    """'I tried this' / 'Not useful' on a suggestion of the running lesson."""
    data = request.get_json(silent=True) or {}
    if not controls_running_lesson(get_engine()):
        return refuse_other_lesson()
    ok = get_engine().record_tip_feedback(str(data.get("tip_id", "")), data.get("verdict"))
    if not ok:
        return jsonify({"ok": False, "message": "This suggestion is no longer shown or was already answered."}), 400
    return jsonify({"ok": True})


@app.route("/api/activity", methods=["POST"])
@login_required
def api_activity():
    """Lecture / Group work / Quiz / Video, next to Start/Stop (also during a lesson)."""
    activity = (request.get_json(silent=True) or {}).get("activity")
    if activity not in config.ACTIVITIES:
        return jsonify({"ok": False, "message": "Unknown activity."}), 400
    if not controls_running_lesson(get_engine()):
        return refuse_other_lesson()
    get_engine().set_activity(activity)
    return jsonify({"ok": True, "activity": activity})


@app.route("/api/coach/status")
@login_required
def api_coach_status():
    """Small status for every page (common.js): Coach pop-ups, sound and F9 work on all pages."""
    engine = get_engine()
    snap = engine.snapshot()
    response = jsonify({"running": snap["running"], "sound": snap["settings"]["sound"],
                        "discreet": snap["settings"]["discreet"], "coach": snap["coach"],
                        "class_name": snap["class_name"] if snap["running"] else None})   # phone top bar
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/api/coach/<action>", methods=["POST"])
@login_required
def api_coach(action):
    """Teaching-mode Coach buttons: ask (F9: status + one suggestion), another (Another idea),
    tried (I'll try it), quiet (Quiet 15 min), resume (end quiet), break (Break taken)."""
    engine = get_engine()
    if not engine.running:
        return jsonify({"ok": False, "message": "Start a session first."}), 400
    if not controls_running_lesson(engine):
        return refuse_other_lesson()
    if action == "ask":
        return jsonify({"ok": True, "message": engine.coach_ask()})
    if action == "another":
        return jsonify({"ok": True, "message": engine.coach_another()})
    if action == "tried":
        tip_id = str((request.get_json(silent=True) or {}).get("tip_id", ""))
        if not engine.coach_tried(tip_id):
            return jsonify({"ok": False, "message": "This tip was already noted."}), 400
        return jsonify({"ok": True, "message": "Noted - engagement is checked again in 3 minutes."})
    if action == "quiet":
        engine.coach_quiet()
        return jsonify({"ok": True, "message": f"Quiet for {config.COACH_QUIET_MINUTES} minutes."})
    if action == "resume":
        engine.coach_resume()
        return jsonify({"ok": True, "message": "Coach messages are on again."})
    if action == "break":
        engine.coach_break_taken()
        return jsonify({"ok": True, "message": "Break noted - the break timer starts again."})
    if action == "panel":                     # Job 3: "Ask now" on the AI Coach panel - rebuilt at once
        return jsonify({"ok": True, "panel": engine.ai_coach_now()})
    if action == "tip-feedback":              # Job 3: 👍 Useful / 👎 Not useful on an AI Coach tip
        data = request.get_json(silent=True) or {}
        if db.is_viewer(g.user):
            abort(403)
        record = engine.ai_coach_feedback(str(data.get("tip_id", "")), data.get("answer"))
        if record is None:
            return jsonify({"ok": False, "message": "Unknown tip or answer."}), 400
        return jsonify({"ok": True, "message": "Thank you - saved as numbers only."})
    abort(404)


@app.route("/api/labels", methods=["POST"])
@login_required
def api_labels():
    """Show or hide the 'S03 Sad' labels on the camera picture."""
    if not controls_running_lesson(get_engine()):
        return refuse_other_lesson()
    show = bool((request.get_json(silent=True) or {}).get("show", True))
    get_engine().apply_settings(show_labels=show)
    return jsonify({"show_labels": show})


@app.route("/video_feed")
@login_required
def video_feed():
    """Live camera picture as MJPEG (a never-ending series of JPEG pictures).
    The pictures come from memory and are never saved. Privacy: the camera picture never leaves the
    laptop - people who open the dashboard through the tunnel (internet) are refused."""
    if g.get("remote"):
        abort(403)
    # an admin who is not teaching this lesson sees the picture only while the teacher shares it
    if db.is_admin(g.user) and get_engine().running and not controls_running_lesson(get_engine()) \
            and not hod_live.is_shared(get_engine()):
        abort(403)
    # another device on the Wi-Fi (opened by IP) gets the smaller stream; this laptop gets the full picture
    small = request.remote_addr is not None and not request.remote_addr.startswith(("127.", "::1"))
    return Response(mjpeg_stream(get_engine(), small), mimetype="multipart/x-mixed-replace; boundary=frame",
                    headers={"Cache-Control": "no-store"})


STREAM_KEEPALIVE_SECONDS = 1.0     # no new picture for this long -> send the last one again (see below)
_small_jpeg = {"source": None, "small": None}
_small_lock = threading.Lock()


def small_jpeg(jpeg):
    """The same picture, smaller (640 px wide, quality 60), for devices on the Wi-Fi. Made only when such a
    device watches, once per picture (shared by all of them), in memory only - never saved."""
    import cv2
    import numpy as np
    with _small_lock:
        if _small_jpeg["source"] is not jpeg:
            picture = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_REDUCED_COLOR_2)   # decoded at half size
            if picture is not None and picture.shape[1] > config.LAN_STREAM_WIDTH:
                height = int(picture.shape[0] * config.LAN_STREAM_WIDTH / picture.shape[1])
                picture = cv2.resize(picture, (config.LAN_STREAM_WIDTH, height), interpolation=cv2.INTER_AREA)
            ok, buffer = (cv2.imencode(".jpg", picture, [cv2.IMWRITE_JPEG_QUALITY, config.LAN_STREAM_QUALITY])
                          if picture is not None else (False, None))
            _small_jpeg["source"], _small_jpeg["small"] = jpeg, buffer.tobytes() if ok else jpeg
        return _small_jpeg["small"]


STREAM_WAIT_SECONDS = 0.25        # longest wait for a new picture before the loop checks again (Stop, keep-alive)


def mjpeg_stream(engine, small=False):
    last_sent, sent_at = None, time.monotonic()
    gap = 1 / config.LAN_STREAM_MAX_FPS if small else 0
    # v1.3.1 speed: wake up as soon as the camera loop has a new picture (before: checked every 30 ms, so each
    # picture waited ~15-30 ms more). Viewers only get pictures the loop already made - never extra AI work.
    wait = getattr(engine, "wait_for_jpeg", None)
    while engine.running and engine is get_engine() and (not small or app.config.get("LAN_ALLOWED") is not False):
        rest = gap - (time.monotonic() - sent_at)
        if rest > 0:
            time.sleep(rest)              # devices on the Wi-Fi: at most LAN_STREAM_MAX_FPS pictures per second
        jpeg = wait(last_sent, STREAM_WAIT_SECONDS) if wait else engine.latest_jpeg()
        # only send new pictures - and the last one again after 1 s without a new one: a closed page is only
        # noticed when something is sent, so this frees the server thread within 1 s even if the camera stalls
        waited = time.monotonic() - sent_at
        if jpeg is not None and (jpeg is not last_sent or waited > STREAM_KEEPALIVE_SECONDS):
            last_sent, sent_at = jpeg, time.monotonic()
            yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + (small_jpeg(jpeg) if small else jpeg) + b"\r\n"
        elif wait is None:
            time.sleep(0.03)              # an engine without the new-picture signal: check again as before
    # Session stopped (or camera switched): the stream ends, the page opens a new one


# ---------------- feedback ("Report a problem") ----------------

@app.route("/api/feedback", methods=["GET", "POST"])
@login_required
def api_feedback():
    if request.method == "POST":
        values, error = check_feedback(request.get_json(silent=True) or {})
        if error:
            return jsonify({"ok": False, "message": error}), 400
        engine = get_engine()
        snap = engine.snapshot()
        class_id = engine.session_meta.get("class_id")
        if class_id is None:                            # no lesson running: the teacher's last class
            last = db.list_sessions(limit=1, teacher_id=g.user["id"])
            class_id = last[0]["class_id"] if last else None
        camera = ("demo" if engine.is_demo else
                  "connected" if snap["camera"]["connected"] else "not connected" if snap["running"] else "no session")
        db.add_feedback(g.user["id"], class_id, values["problems"], values["other_text"], values["details"],
                        values["severity"], camera, snap["camera"]["fps"], snap["stats"]["total"])
        return jsonify({"ok": True, "message": "Thank you, your feedback was sent.",
                        "tips": tips_for(values["problems"])})

    def as_dict(row):
        return {"id": row["id"], "teacher": row["teacher_name"],
                "class": f"{row['course_code']} · {row['course_name']}" if row["course_code"] else "-",
                "problems": [PROBLEM_TEXT.get(p, p) for p in json.loads(row["problems"])],
                "other_text": row["other_text"], "details": row["details"], "severity": row["severity"],
                "status": row["status"], "date": datetime.fromtimestamp(row["created_at"]).strftime("%d %b %Y %H:%M"),
                "reply": row["reply"] or ""}               # the head of department's answer (shown to the teacher)

    result = {"mine": [as_dict(r) for r in db.list_feedback(g.user["id"], limit=5)]}
    if db.is_admin(g.user):
        result["all"] = [as_dict(r) for r in db.list_feedback(limit=50)]
        result["statuses"] = db.FEEDBACK_STATUSES
        result["counts"] = db.count_feedback()             # New / Seen / Fixed cards + the sidebar badge
    return jsonify(result)


@app.route("/api/feedback/<int:feedback_id>/status", methods=["POST"])
@admin_required
def api_feedback_status(feedback_id):
    status = (request.get_json(silent=True) or {}).get("status")
    if status not in db.FEEDBACK_STATUSES:
        return jsonify({"ok": False, "message": "Unknown status."}), 400
    if not db.set_feedback_status(feedback_id, status):
        abort(404)
    return jsonify({"ok": True, "counts": db.count_feedback()})


@app.route("/api/feedback/<int:feedback_id>/reply", methods=["POST"])
@admin_required
def api_feedback_reply(feedback_id):
    """Head of department: a short answer to the teacher (e.g. "New camera ordered")."""
    reply = str((request.get_json(silent=True) or {}).get("reply", ""))
    if len(reply.strip()) > db.FEEDBACK_REPLY_MAX:
        return jsonify({"ok": False, "message": f"The reply can be at most {db.FEEDBACK_REPLY_MAX} characters."}), 400
    if not db.set_feedback_reply(feedback_id, reply):
        abort(404)
    return jsonify({"ok": True, "message": "Reply saved."})


# ---------------- weekly report ----------------

@app.route("/api/reports/weekly")
@login_required
def api_weekly_report():
    g.extra_text_fields = {"day", "activity"}        # day + activity names are shown as text here
    return jsonify(weekly_report(request.args.get("week"), own_teacher_id(), g.lang))


@app.route("/reports/weekly.csv")
@login_required
def weekly_report_csv():
    report = weekly_report(request.args.get("week"), own_teacher_id(), g.lang)
    return Response(weekly_csv(report, g.lang), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=weekly_report_{report['week']}.csv"})


# ---------------- Critical emotion capture: Review captures + Accepted cases (web/capture_pages.py) ----------------

capture_pages.register(app, login_required, admin_required)


# ---------------- AI Model page (web/model_page.py) ----------------

@app.route("/model")
@login_required
def model_page():
    """My own CNN, the FER2013 dataset and the evaluation results (from results/*.json)."""
    if not config.MODEL_PAGE:
        abort(404)
    data = model_page_data()
    data["playground"] = playground_page_info()
    # Emotion priority (critical / normal) is shown only when the capture feature is switched on
    return render_template("ai_model.html", page="model", data=data, try_faces=config.MODEL_TRY_FACES,
                           capture_priority=capture_store.get_priority() if config.CAPTURE_CRITICAL else None)


# ---------------- Model Playground (AI Model page, Stage B - web/model_playground.py) ----------------

def playground_paused():
    """True while a REAL lesson runs: the playground would slow the live camera (the demo classroom is fine)."""
    engine = app.config.get("ENGINE")
    return bool(engine is not None and engine.running and not engine.is_demo)


def playground_page_info():
    """What the page needs before anything runs: paused?, data present?, faces per class, verified pose numbers.
    Reads files only - never runs the model."""
    from web import model_intelligence
    info = {"paused": playground_paused(), "missing": False, "counts": None, "pose": None}
    try:
        info["counts"] = playground.class_counts()
    except playground.DataMissing:
        info["missing"] = True
    a45, a90 = model_intelligence.result("kdef45"), model_intelligence.result("kdef90")
    if a45["status"] == "measured" and a90["status"] == "measured":
        info["pose"] = {"a45": a45["accuracy"], "a90": a90["accuracy"]}
    return info


def playground_call(work):
    """Shared rules of both playground requests: one at a time (429), paused during a lesson (409),
    data missing (503), model problem (500). Pictures stay in memory."""
    if not config.MODEL_PAGE:
        abort(404)
    if playground_paused():
        return jsonify({"ok": False, "paused": True}), 409
    if not playground.busy.acquire(blocking=False):
        return jsonify({"ok": False, "busy": True}), 429
    try:
        playground.data()
        classifier = get_model_classifier(app.config.get("CAMERA_ENGINE"))
        return work(classifier)
    except playground.DataMissing:
        return jsonify({"ok": False, "missing_data": True}), 503
    except ValueError as problem:
        return jsonify({"ok": False, "message": str(problem)}), 400
    except Exception as problem:             # e.g. the .keras file or TensorFlow is missing
        return jsonify({"ok": False, "message": str(problem)}), 500
    finally:
        playground.busy.release()


@app.route("/api/model/playground/sample", methods=["POST"])
@login_required
def api_playground_sample():
    body = request.get_json(silent=True) or {}
    mode, focus = body.get("mode", "seven"), body.get("focus") or None
    if mode not in ("seven", "random") or (focus is not None and focus not in EMOTIONS):
        return jsonify({"ok": False, "message": "unknown mode or focus"}), 400
    return playground_call(lambda classifier: jsonify(
        {"ok": True, "cards": playground.cards(playground.sample(mode, focus), classifier)}))


@app.route("/api/model/playground/stress", methods=["POST"])
@login_required
def api_playground_stress():
    body = request.get_json(silent=True) or {}
    index, kind = body.get("id"), body.get("kind")
    if kind not in playground.TRANSFORMS or not isinstance(index, int) or isinstance(index, bool) or index < 0:
        return jsonify({"ok": False, "message": "unknown picture or change"}), 400

    def work(classifier):
        if index >= len(playground.data()["faces"]):
            raise ValueError("unknown picture")
        return jsonify({"ok": True, "result": playground.stress(index, kind, classifier)})
    return playground_call(work)


@app.route("/api/model/try", methods=["POST"])
@login_required
def api_model_try():
    """'Try the model': the real CNN classifies random FER2013 test faces (pictures sent from memory only)."""
    if not config.MODEL_PAGE:
        abort(404)
    try:
        classifier = get_model_classifier(app.config.get("CAMERA_ENGINE"))
        faces = try_model(config.MODEL_TRY_FACES, classifier)
    except FileNotFoundError as problem:
        return jsonify({"ok": False, "message": str(problem)}), 400
    except Exception as problem:             # e.g. the .keras file or TensorFlow is missing
        return jsonify({"ok": False, "message": f"The model could not be loaded: {problem}"}), 500
    # "model": which model answered - the live v3 + v4b mix, the same one as on the Live Monitor
    return jsonify({"ok": True, "faces": faces, "correct": sum(f["correct"] for f in faces),
                    "model": classifier_name(classifier)})


# ---------------- proof with real use (web/evaluation.py) ----------------

def evaluation_enabled():
    if not config.EVALUATION_PAGE:
        abort(404)


@app.route("/evaluation")
@login_required
def evaluation():
    """Real-class check (observer vs alerts), SUS questionnaire, student notice."""
    evaluation_enabled()
    # Critical emotion capture: lecturer-confirmed precision (numbers only; own lessons, head of dept: all)
    capture_stats = capture_store.review_stats(own_teacher_id()) if capture_rules.is_enabled() else None
    capture_class_list = [dict(c) for c in db.list_classes(own_teacher_id())] if capture_stats else []
    return render_template("evaluation.html", page="evaluation", questions=SUS_QUESTIONS,
                           tolerance=config.REAL_CHECK_TOLERANCE_MINUTES, capture_stats=capture_stats,
                           capture_class_list=capture_class_list, observer_study=config.OBSERVER_STUDY)


def finished_sessions():
    """The user's finished lessons (administrator: all), newest first."""
    return [s for s in db.list_sessions(limit=50, teacher_id=own_teacher_id()) if s["ended_at"]]


@app.route("/api/evaluation")
@login_required
def api_evaluation():
    evaluation_enabled()
    user_filter = own_teacher_id()      # administrator / viewer: everything
    sus = db.list_sus(user_filter)
    return jsonify({
        "sessions": [{"id": s["id"], "label": session_label(s),
                      "minutes": round((s["ended_at"] - s["started_at"]) / 60)} for s in finished_sessions()],
        "checks": [dict(c) for c in db.list_real_checks(user_filter)],
        "sus": [{k: a[k] for k in ("participant", "role", "score", "answers")} | {"grade": sus_grade(a["score"])}
                for a in sus],
        "sus_average": round(sum(a["score"] for a in sus) / len(sus), 1) if sus else None,
    })


@app.route("/api/evaluation/real-check", methods=["POST"])
@login_required
def api_real_check():
    """Observer minutes ('5, 12-14, 30') for one finished lesson -> matches / missed / false alerts."""
    evaluation_enabled()
    data = request.get_json(silent=True) or {}
    session_row = next((s for s in finished_sessions() if s["id"] == data.get("session_id")), None)
    if session_row is None:
        return jsonify({"ok": False, "message": "Choose one of your finished lessons."}), 400
    lesson_minutes = int((session_row["ended_at"] - session_row["started_at"]) // 60)
    try:
        observed = parse_minutes(str(data.get("observed", ""))[:500], lesson_minutes)
    except ValueError as problem:
        return jsonify({"ok": False, "message": str(problem)}), 400
    result = compare(observed, alert_periods_in_minutes(session_row, db.get_alerts(session_row["id"])))
    if data.get("save"):
        db.save_real_check(session_row["id"], g.user["id"], ",".join(map(str, observed)), result)
    return jsonify({"ok": True, "result": result, "saved": bool(data.get("save"))})


@app.route("/api/evaluation/sus", methods=["POST"])
@login_required
def api_sus():
    """One filled-in SUS questionnaire. participant = a short code like 'L1' (no names needed)."""
    evaluation_enabled()
    data = request.get_json(silent=True) or {}
    participant = str(data.get("participant", "")).strip()[:10] or "-"
    role = data.get("role") if data.get("role") in ("Lecturer", "Head of department", "Other") else "Other"
    try:
        answers = [int(a) for a in data.get("answers", [])]
        score = sus_score(answers)
    except (TypeError, ValueError):
        return jsonify({"ok": False, "message": "Please answer all 10 questions (1 to 5)."}), 400
    db.save_sus(g.user["id"], participant, role, answers, score)
    return jsonify({"ok": True, "score": score, "grade": sus_grade(score),
                    "message": f"Saved. SUS score {score:g} / 100 ({sus_grade(score)})."})


@app.route("/evaluation/real_class.csv")
@login_required
def real_checks_download():
    evaluation_enabled()
    rows = db.list_real_checks(own_teacher_id())
    return Response(real_checks_csv(rows, g.lang), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=real_class_checks.csv"})


@app.route("/evaluation/sus.csv")
@login_required
def sus_download():
    evaluation_enabled()
    rows = db.list_sus(own_teacher_id())
    return Response(sus_csv(rows, g.lang), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=sus.csv"})


@app.route("/evaluation/sus/print")
@login_required
def sus_print():
    """Printable SUS form (for lecturers who prefer paper)."""
    evaluation_enabled()
    return render_template("sus_print.html", questions=SUS_QUESTIONS)


# ---------------- observer study (upgrade Step D, web/observer_eval.py) ----------------

def observer_study_enabled():
    if not config.EVALUATION_PAGE or not config.OBSERVER_STUDY:
        abort(404)


def observer_round(engine, now):
    """Round number (0, 1, 2 ...) and the seconds left in it: one round = OBSERVER_ROUND_SECONDS."""
    passed = now - (engine.session_start or now)
    return int(passed // config.OBSERVER_ROUND_SECONDS), int(config.OBSERVER_ROUND_SECONDS - passed % config.OBSERVER_ROUND_SECONDS)


@app.route("/evaluation/observe")
@login_required
def observer_page():
    """The observer's page: rate each visible student (anonymous ID) High / Medium / Low every round."""
    observer_study_enabled()
    return render_template("observer.html", page="evaluation", round_seconds=config.OBSERVER_ROUND_SECONDS)


@app.route("/api/evaluation/observe/status")
@login_required
def api_observer_status():
    """Running lesson, round, the students in view and the ones this observer already rated in this round."""
    observer_study_enabled()
    engine, saver = get_engine(), app.config.get("SAVER")
    observer = request.args.get("observer") if request.args.get("observer") in ("O1", "O2", "O3") else "O1"
    if not engine.running or engine.is_demo or not (saver and saver.session_id):
        return jsonify({"running": False})
    number, left = observer_round(engine, time.time())
    done = {r["anon_id"]: r["rating"] for r in db.list_observer_ratings([saver.session_id])
            if r["round"] == number and r["observer"] == observer}
    return jsonify({"running": True, "round": number + 1, "seconds_left": left, "neutral": engine.neutral_boxes,
                    "students": sorted(s["id"] for s in engine.snapshot()["students"]), "rated": done})


@app.route("/api/evaluation/observe", methods=["POST"])
@login_required
def api_observer_rating():
    """One rating. The system's answers of THIS moment are saved with it (both rules), never shown to the observer."""
    observer_study_enabled()
    engine, saver = get_engine(), app.config.get("SAVER")
    data = request.get_json(silent=True) or {}
    if not engine.running or engine.is_demo or not (saver and saver.session_id):
        return jsonify({"ok": False, "message": "Observer ratings are only for a running real lesson."}), 400
    if data.get("observer") not in ("O1", "O2", "O3") or data.get("rating") not in ("High", "Medium", "Low"):
        return jsonify({"ok": False, "message": "Choose the observer and High, Medium or Low."}), 400
    state = engine.student_now(str(data.get("anon_id", "")))
    if state is None:
        return jsonify({"ok": False, "message": "This student is not in view now."}), 404
    levels = state.get("levels") or {"emotion_only": state["level"]}       # head direction off: emotion only
    now = time.time()
    db.save_observer_rating(saver.session_id, g.user["id"], now, observer_round(engine, now)[0], data["observer"],
                            state["id"], data["rating"], {**levels, "head": state.get("head")})
    return jsonify({"ok": True})


@app.route("/api/evaluation/neutral-view", methods=["POST"])
@login_required
def api_neutral_view():
    """White boxes with the ID only on the camera (observers must not see the system's answer)."""
    observer_study_enabled()
    if not controls_running_lesson(get_engine()):
        return refuse_other_lesson()
    get_engine().neutral_boxes = bool((request.get_json(silent=True) or {}).get("on"))
    return jsonify({"ok": True, "neutral": get_engine().neutral_boxes})


@app.route("/api/evaluation/agreement")
@login_required
def api_observer_agreement():
    """Observer agreement + emotion_only vs multi_cue against the observers (own lessons; head of dept: all)."""
    observer_study_enabled()
    lessons = [s["id"] for s in db.list_sessions(limit=500, teacher_id=own_teacher_id())]
    return jsonify(evaluate_observers(db.list_observer_ratings(lessons)))


@app.route("/evaluation/observer_ratings.csv")
@login_required
def observer_ratings_download():
    observer_study_enabled()
    lessons = [s["id"] for s in db.list_sessions(limit=500, teacher_id=own_teacher_id())]
    rows = [[r["session_id"], datetime.fromtimestamp(r["time"]).strftime("%Y-%m-%d %H:%M:%S"), r["round"] + 1,
             r["observer"], r["anon_id"], r["rating"], r["system_emotion_only"], r["system_multi_cue"], r["head"]]
            for r in db.list_observer_ratings(lessons)]
    text = to_csv(["Lesson", "Time", "Round", "Observer", "Student", "Rating", "System emotion only",
                   "System multi-cue", "Head"], rows, g.lang)
    return Response(text, mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=observer_ratings.csv"})


@app.route("/privacy")
def privacy_page():
    """The full privacy text (both modes + the current mode). No login needed: students may read it too."""
    return render_template("privacy.html")


@app.route("/evaluation/notice")
@login_required
def student_notice():
    """Printable notice for students: emotion monitoring, no images saved."""
    evaluation_enabled()
    return render_template("student_notice.html", capture_on=capture_rules.is_enabled())


@app.route("/reports/weekly/print")
@login_required
def weekly_report_print():
    """A clean page for 'Export PDF': the browser's print dialog saves it as PDF."""
    return render_template("weekly_print.html", report=weekly_report(request.args.get("week"), own_teacher_id(), g.lang))


# ---------------- administrator: teachers + classes ----------------

@app.route("/api/users", methods=["POST"])
@admin_required
def api_add_user():
    data = request.get_json(silent=True) or {}
    name, email = str(data.get("name", "")).strip(), db.normal_email(data.get("email", ""))
    password, role = str(data.get("password", "")), data.get("role", "Teacher")
    if not (1 <= len(name) <= 60) or not db.valid_email(email):
        return jsonify({"ok": False, "message": "Please enter a name and a valid email."}), 400
    if password_problem(password, email):
        return jsonify({"ok": False, "message": password_problem(password, email)}), 400
    if role not in db.ROLES:
        return jsonify({"ok": False, "message": "Unknown role."}), 400
    if db.get_user_by_email(email):
        return jsonify({"ok": False, "message": "An account with this email already exists."}), 400
    try:
        user_id = db.create_user(name, email, password, role)
    except sqlite3.IntegrityError:                 # the same email sent twice at the same moment (double tap)
        return jsonify({"ok": False, "message": "An account with this email already exists."}), 400
    return jsonify({"ok": True, "message": f"{role} {name} added.", "user_id": user_id})


# v1.4.3: the class form and the Edit window. The administrator can do this from the laptop AND from a LAN
# device (iPad, phone): it changes accounts and classes only, never the camera (LAPTOP_ONLY_FOR_ADMIN).
CLASS_LIMITS = {"course_code": 20, "course_name": 80, "room": 40}


def class_fields(data):
    """(code, name, room) from the form, trimmed and cut to the same lengths as the page's fields."""
    return tuple(str(data.get(k, "")).strip()[:n] for k, n in CLASS_LIMITS.items())


def assignable_teacher(teacher_id):
    """The account if it is a Teacher that was not deleted, else None (classes are taught by Teachers)."""
    try:
        teacher = db.get_user(int(teacher_id))
    except (TypeError, ValueError):
        return None
    return teacher if teacher is not None and teacher["role"] == "Teacher" and not db.is_deleted(teacher) else None


@app.route("/api/classes", methods=["POST"])
@admin_required
def api_add_class():
    data = request.get_json(silent=True) or {}
    teacher = assignable_teacher(data.get("teacher_id"))
    code, name, room = class_fields(data)
    if teacher is None or not code or not name:
        return jsonify({"ok": False, "message": "Choose a teacher and enter a course code and name."}), 400
    same = db.find_class(code)
    if same is not None:                         # no second copy: give the existing class to the teacher instead
        return jsonify({"ok": False, "class_id": same["id"],
                        "message": f"Class {same['course_code']} already exists. Use Edit → Assign to give it "
                                   f"to {teacher['name']}."}), 400
    class_id = db.create_class(teacher["id"], code, name, room, capture_allowed=False)   # never on by itself
    return jsonify({"ok": True, "class_id": class_id, "message": f"Class {code} added for {teacher['name']}."})


@app.route("/api/classes/<int:class_id>", methods=["POST"])
@admin_required
def api_edit_class(class_id):
    """Changes a class's code, name and room (the class, its lessons and reports stay the same class)."""
    if db.get_class(class_id) is None:
        return jsonify({"ok": False, "message": "This class does not exist any more."}), 404
    code, name, room = class_fields(request.get_json(silent=True) or {})
    if not code or not name:
        return jsonify({"ok": False, "message": "Enter a course code and name."}), 400
    if db.find_class(code, except_id=class_id) is not None:
        return jsonify({"ok": False, "message": f"Another class already uses the code {code}."}), 400
    db.update_class(class_id, code, name, room)
    return jsonify({"ok": True, "message": f"Class {code} saved."})


@app.route("/api/classes/<int:class_id>/teachers", methods=["POST"])
@admin_required
def api_class_teacher(class_id):
    """{"teacher_id": 5, "assigned": true|false}: gives an EXISTING class to a teacher, or takes it away.
    Taking it away removes only the assignment - the class, its lessons and reports stay."""
    data = request.get_json(silent=True) or {}
    klass, teacher = db.get_class(class_id), assignable_teacher(data.get("teacher_id"))
    if klass is None or teacher is None:
        return jsonify({"ok": False, "message": "Choose a teacher and one of the classes."}), 400
    code = klass["course_code"]
    if data.get("assigned", True):
        db.assign_class(class_id, teacher["id"])
        return jsonify({"ok": True, "message": f"Class {code} assigned to {teacher['name']}."})
    engine = get_engine()
    meta = engine.session_meta or {}
    if engine.running and meta.get("class_id") == class_id and meta.get("teacher_id") == teacher["id"]:
        return jsonify({"ok": False, "message": f"{teacher['name']} is teaching {code} right now. "
                                                "Remove the class after the lesson."}), 409
    db.unassign_class(class_id, teacher["id"])
    return jsonify({"ok": True, "message": f"Class {code} removed from {teacher['name']}. "
                                           "The class and its old lessons are kept."})


@app.route("/api/users/<int:user_id>", methods=["POST"])
@admin_required
def api_edit_user(user_id):
    """Edit window: changes the name and email of a Teacher or Viewer (the account and its lessons stay)."""
    user = db.get_user(user_id)
    if user is None or db.is_deleted(user) or user["role"] not in ("Teacher", "Viewer"):
        return jsonify({"ok": False, "message": "Only Teacher and Viewer accounts can be edited here."}), 400
    data = request.get_json(silent=True) or {}
    name, email = str(data.get("name", "")).strip(), db.normal_email(data.get("email", ""))
    if not (1 <= len(name) <= 60) or not db.valid_email(email):
        return jsonify({"ok": False, "message": "Please enter a name and a valid email."}), 400
    if not db.update_account(user_id, name, email):
        return jsonify({"ok": False, "message": "An account with this email already exists."}), 400
    return jsonify({"ok": True, "message": f"{name} saved."})


@app.route("/api/users/<int:user_id>/delete", methods=["POST"])
@admin_required
def api_delete_user(user_id):
    """Deletes a Teacher or Viewer account (after the page asked "Are you sure?"). Never an administrator, never
    while that teacher's lesson runs. Old lessons and reports are kept (db.delete_account)."""
    user = db.get_user(user_id)
    if user is None or db.is_deleted(user):
        return jsonify({"ok": False, "message": "This account does not exist any more."}), 404
    if user["role"] not in ("Teacher", "Viewer"):
        return jsonify({"ok": False, "message": "Administrator accounts cannot be deleted."}), 403
    engine = get_engine()
    meta = engine.session_meta or {}
    if engine.running and user_id in (meta.get("teacher_id"), meta.get("started_by")):
        return jsonify({"ok": False, "message": f"{user['name']} is teaching a lesson right now. "
                                                "Delete the account after the lesson."}), 409
    db.delete_account(user_id)
    return jsonify({"ok": True, "message": f"{user['name']}'s account was deleted. Old lessons and reports are kept."})


# ---------------- start ----------------

def already_running(port):
    """True if something already answers on this port on this laptop (= the dashboard is open already)."""
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def make_engine(source):
    if source == "demo":
        from core.demo import DemoEngine
        return DemoEngine()
    print("Loading the AI model and face detector (this takes a few seconds)...")
    from core.engine import CameraEngine
    engine = CameraEngine(source)
    app.config["CAMERA_ENGINE"] = engine
    # one line in the server window: which model set is really loaded (config.LIVE_MODEL_SET)
    clf = engine.classifier
    partner = getattr(clf, "partner", None) if clf.mode == "ensemble_pose" else None
    print(f"Live model set: {config.LIVE_MODEL_SET} = {os.path.basename(config.MODEL_PATH)}"
          + (f" + {partner}" if partner else " (alone)")
          + f" | tuned weights {'ON' if config.ENSEMBLE_TUNED_WEIGHTS else 'OFF'}"
          + f", emotion bias {'ON' if config.CLASS_BIAS_CALIBRATION else 'OFF'}")
    return engine


def move_old_databases():
    """v1.3.0: moves smart_classroom.db / demo_classroom.db (with their -wal / -shm files) from the project folder
    into data\\ - once, while this program holds the old lock, so no other dashboard can be writing. The files are
    moved, never copied or changed. Returns None (nothing to do), True (moved) or False (still in use elsewhere)."""
    if config.RUNNING_TESTS:
        return None
    moved = None
    for old in (config.LEGACY_DATABASE_PATH, config.LEGACY_DEMO_DATABASE_PATH):
        new = os.path.join(config.DATA_DIR, os.path.basename(old))
        in_use = {os.path.normcase(os.path.abspath(p)) for p in (config.DATABASE_PATH, config.DEMO_DATABASE_PATH)}
        if os.path.normcase(os.path.abspath(old)) not in in_use:     # another database was chosen (portable, a copy)
            continue
        if not os.path.exists(old) or os.path.exists(new):
            continue
        if not instance_lock.acquire(old):
            return False
        try:
            os.makedirs(config.DATA_DIR, exist_ok=True)
            # first every change waiting in the -wal file is written into the database file itself, so the ONE
            # main file holds everything; if moving it fails, the old place is still complete
            import sqlite3
            connection = sqlite3.connect(old, timeout=config.DATABASE_BUSY_TIMEOUT_SECONDS)
            try:
                connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                connection.close()
            os.replace(old, new)
            for suffix in ("-wal", "-shm"):              # now empty helper files: moved along with it
                if os.path.exists(old + suffix):
                    os.replace(old + suffix, new + suffix)
        finally:
            instance_lock.release(old)
        print(f"Moved {os.path.basename(old)} into the data folder (v1.3.0 folder layout).")
        for name in ("DATABASE_PATH", "REAL_DATABASE_PATH", "PROJECT_DATABASE_PATH", "DEMO_DATABASE_PATH"):
            if os.path.normcase(getattr(config, name)) == os.path.normcase(old):
                setattr(config, name, new)
        moved = True
    return moved


def main():
    parser = argparse.ArgumentParser(description="Smart Classroom teacher dashboard")
    parser.add_argument("--demo", action="store_true", help="simulated classroom, no camera or model needed")
    parser.add_argument("--port", type=int, default=config.PORT)
    args = parser.parse_args()
    config.PORT = args.port               # v1.3.0: the LAN address and QR code show the port really used

    # Speed plan Step 2: the dashboard is already running -> stop here, BEFORE loading a second AI model
    if config.SINGLE_INSTANCE_CHECK and already_running(args.port):
        print(f"The dashboard is already running: open http://{config.BROWSER_HOST}:{args.port} in your browser.\n"
              "(Starting it a second time would load the AI model twice and fight for the camera.)")
        return 3
    # v1.3.0 folder layout: a database still in the project folder is moved into data\ (only when no other
    # dashboard uses it). If an older dashboard is still running from the old place, nothing is moved.
    if move_old_databases() is False:
        print("Another Smart Classroom dashboard is still using the database in the old place (a lesson may be "
              "running).\nClose the other dashboard window first - nothing was changed.")
        return 3
    # Phase 1 session reliability: one dashboard per database. The lock is held until the program ends (Windows
    # releases it after a crash too). A second dashboard stops here, BEFORE it could close a running lesson.
    if not instance_lock.acquire(config.DATABASE_PATH):
        print("Another Smart Classroom dashboard is already using this database (a lesson may be running).\n"
              "Close the other dashboard window first - nothing was changed.")
        return 3
    locked_path = config.DATABASE_PATH           # (demo mode switches DATABASE_PATH later)
    try:
        return run_dashboard(args)
    finally:
        instance_lock.release(locked_path)        # the program ends (or a test's main() returns): lock free again


def run_dashboard(args):
    """Everything main() did after the start checks (unchanged), while this program holds the dashboard lock."""
    created = db.init_db()
    if config.PRESENTATION_DATABASE and db.get_capture_switch():
        db.save_capture_switch(False)      # v1.3.0: never face photos in the portable presentation edition
    apply_capture_switch()           # the head of department's on/off switch (Settings & Help) wins over config.py
    if created:
        # Shown ONCE (random first passwords, nothing written in the code or saved as text) - write them down
        print("Created the first accounts. Their random first passwords are shown ONLY NOW - write them down and")
        print("change them after the first login (Settings & Help -> Account):")
        for account in created:
            print(f"  {account['role']:<14} {account['email']}  /  {account['password']}")

    # Online mode: never with a first (default) password
    if config.ONLINE_MODE:
        weak = online.accounts_with_default_password()
        if weak:
            print("ONLINE MODE REFUSED: these accounts still use their default password:\n  " + "\n  ".join(weak)
                  + "\nSign in on this laptop, change the password in Settings & Help -> Account, then try again.")
            return 2
    # Critical emotion capture: delete every photo whose time is over - at EVERY start (even with the
    # feature switched off, so no photo stays longer than RETENTION_DAYS). Prints only numbers.
    capture_service.run_cleanup()
    saved = db.get_settings()           # the teacher's choices from the Settings page
    if not config.DEMO_MODE:
        if args.demo:
            print("Demo mode is switched off (config.py: DEMO_MODE = False). The dashboard shows real data only.\n"
                  "Use start_camera.bat - or set DEMO_MODE = True for a presentation.")
            return
        if saved["camera_source"] == "demo":
            saved["camera_source"] = config.CAMERA_SOURCE      # an old "demo" choice -> the real camera
    if args.demo or saved["camera_source"] == "demo":
        # Demo is for testing only: from here on everything goes to the separate demo database
        # (accounts, classes and settings are copied; the real database is only read)
        db.prepare_demo_database()
        saved = db.get_settings()
        saved["camera_source"] = "demo"
        db.save_settings(saved)          # demo database only: the Settings page shows "Demo mode"
        print("DEMO mode - simulated data, saved only in", config.DEMO_DATABASE_PATH)
    if not db.in_demo_database():
        capture_service.start_daily_cleanup()       # ... and once a day while the dashboard is open
    engine = make_engine(saved["camera_source"])
    # Every session, per-second record and alert is saved to the database (numbers only).
    # Phase 1: by the background writer, so the camera loop never waits for the database; at the end of the
    # program everything still in its queue is written first (normal shutdown).
    writer = None
    if config.DB_BACKGROUND_WRITER:
        import atexit
        from database.db_writer import DatabaseWriter
        writer = app.config["DB_WRITER"] = DatabaseWriter()
        atexit.register(writer.flush)
    engine.listener = app.config["SAVER"] = SessionSaver(writer=writer)
    app.config["ENGINE"] = engine
    apply_settings_to_engine(engine, saved)

    if args.demo:
        # Demo starts at once (ready for a presentation), as a lesson of the default teacher's first class
        teacher = db.get_user_by_email(db.DEFAULT_ACCOUNTS[0]["email"])
        classes = db.list_classes(teacher["id"]) if teacher else []
        if classes:
            engine.session_meta = {"teacher_id": teacher["id"], "class_id": classes[0]["id"]}
            engine.class_name = db.class_label(classes[0])
        engine.start_session()
        if teacher:
            engine.coach.working_tips = db.working_tips(teacher["id"])

    shown_host = config.BROWSER_HOST if config.HOST == "127.0.0.1" else config.HOST
    print(f"Smart Classroom dashboard ({engine.camera_name}): http://{shown_host}:{args.port}")
    host = config.HOST
    app.config["LAN_LISTENING"] = app.config["LAN_ALLOWED"] = lan_mode_on()
    if app.config["LAN_LISTENING"]:
        host = "0.0.0.0"                    # the local network too (internet addresses are still refused)
        print(f"LAN mode is ON: open {phone.dashboard_url() or '(no local network found)'} on another device "
              "(same Wi-Fi or the phone's hotspot).")
    serve(app, host, args.port)


def lan_mode_on():
    """LAN mode: the admin switch on the Health page (saved in the database) or config.ALLOW_PHONE_ACCESS.
    v1.3.0: the portable launchers decide for one run - SMART_CLASSROOM_LAN "1" (START_PRESENTATION_LAN.bat)
    or "0" (START_SMART_CLASSROOM.bat: this computer only, whatever the database says)."""
    chosen = os.environ.get("SMART_CLASSROOM_LAN")
    if chosen in ("0", "1"):
        return chosen == "1"
    return bool(config.ALLOW_PHONE_ACCESS or db.get_lan_mode())


def listen_addresses(host, port):
    """Where Waitress listens. v1.3.0 speed fix: the browser opens http://localhost:5000, and Windows answers
    "localhost" with ::1 (IPv6) FIRST - with nobody listening there, every new connection waited about 2 seconds
    before falling back to 127.0.0.1. So this computer's own IPv6 address ::1 is added (still this computer only;
    LAN mode keeps 0.0.0.0 for the local network). Skipped when the laptop has no IPv6 or ::1 is busy."""
    addresses = f"{host}:{port}"
    if host in ("127.0.0.1", "0.0.0.0") and socket.has_ipv6:
        try:
            with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as probe:
                probe.bind(("::1", port))
            addresses += f" [::1]:{port}"
        except OSError:
            pass
    return addresses


def serve(flask_app, host, port, background=False):
    """Starts the web server. Waitress (many threads, made for real use) when it is installed, else the
    Flask server with threads (as before). Returns the server's name. background=True: in a thread (tests/tools)."""
    try:
        import waitress
    except ImportError:
        waitress = None
    if waitress is not None:
        name = f"Waitress ({config.WEB_THREADS} threads)"
        # every open Live Monitor keeps 1 thread for the camera stream, so there are enough threads for
        # several devices; channel_timeout closes connections of devices that left
        listen = listen_addresses(host, port)
        run = lambda: waitress.serve(flask_app, listen=listen, threads=config.WEB_THREADS,  # noqa: E731
                                     channel_timeout=60, ident="SmartClassroom", _quiet=True,
                                     outbuf_high_watermark=config.WEB_BUFFER_BYTES)     # a slow phone never falls far behind
    else:
        name = "Flask server with threads (Waitress is not installed: pip install waitress)"
        run = lambda: flask_app.run(host=host, port=port, debug=False, threaded=True,  # noqa: E731
                                    use_reloader=False)
    if background:
        threading.Thread(target=run, daemon=True).start()
        return name
    print("Web server:", name)
    run()
    return name


if __name__ == "__main__":
    main()
