# ============================================================
# SMART CLASSROOM - "English left over" check (languages plan, Step 4)
#
# Opens every page in Kurdish (ckb) and Bahasa Melayu (ms) in a real browser (Microsoft Edge,
# headless, so the JavaScript texts are checked too) and lists any English text still shown.
# It also translates the messages the Python code makes (Coach, advice, errors, summaries ...).
#
#   python tools\translations\check_english_left.py
#
# - Runs on a COPY of smart_classroom.db in a temporary folder (the real database is only read).
# - The Live Monitor needs moving numbers, so this check uses the simulated classroom INSIDE the
#   temporary copy only (like the unit tests). Nothing is shown on the real dashboard.
# - Ignored: names that stay as they are (FER2013, YuNet, Haar Cascade, CNN layer names, file
#   names, F9, PDF, Windows + P, Extend, test_videos, 127.0.0.1 ...) and text people typed
#   themselves (names, emails, course names), which the pages mark with translate="no".
# ============================================================

import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from html.parser import HTMLParser

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT)

import config                                                           # noqa: E402

PORT = 5091
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PAGES = ["login", "live", "alerts", "model", "settings", "evaluation", "manage", "health", "evaluation/notice",
         "evaluation/sus/print", "this-page-does-not-exist"]
# Names that stay as they are (from the languages plan) + technical words that are not English text
KEEP = [r"FER2013", r"YuNet", r"Haar Cascade", r"Haar", r"CNN", r"Conv", r"BatchNorm", r"MaxPool", r"Dropout",
        r"Dense", r"softmax", r"Adam", r"categorical cross-entropy", r"F9", r"PDF", r"Windows \+ P", r"Extend",
        r"test_videos", r"127\.0\.0\.1", r"SUS", r"CSV", r"USB", r"CPU", r"AI", r"Zoom", r"Teams", r"DEMO",
        r"KB", r"px", r"JPEG",                     # units / file type (critical emotion capture card)
        r"\blang\b", r"\bL1\b", r"\bS\d\d\b", r"\b[A-Z]{2,4}\d{2,4}\b", r"\bQ\d+\b", r"\bfps\b", r"\bms\b",
        r"\S+@\S+", r"[\w./\\<>-]+\.(?:py|keras|md|bat|mp4|json)\b", r"dataset/FER2013/test/<emotion>/", r"\d+x\d+",
        r"\bx\b", r"V\d", r"\.mp4", r"Wi-Fi", r"v6-arch", r"\bRAM\b", r"FPS", r"\d{4}-\d\d-\d\d \d\d:\d\d", r"\bLAN\b", r"\bIP\b",
        r"\bMB\b", r"\bGB\b", r"\bv3\+v6arch_tuned\b", r"iPhone", r"Safari", r"QR", r"https?://\S+",
        # AI Model page: dataset / model / measure names and a key name (stay as they are in every language)
        r"FER\+", r"RAF-DB", r"\bEMA\b", r"\bECE\b", r"\bEsc\b", r"\bW6\b", r"\bv\d+[a-z]?\b",
        r"Li, Deng (?:&|&amp;) Du, CVPR 2017", r"Li (?:&|&amp;) Deng, IEEE TIP 2019",      # RAF-DB citation (names)
        # the language menu writes each language in its own language
        r"\bEnglish\b", r"Bahasa Melayu",
        # example data used below (a teacher's name and a video file name, typed by people)
        r"\bSarah\b", r"lesson\.mp4"]
KEEP_RE = re.compile("|".join(KEEP))
LATIN_WORD = re.compile(r"[A-Za-z]{2,}")
ESCAPED_TWICE = re.compile(r"&(amp|lt|gt|quot|#\d+);")       # e.g. a title showing "SETTINGS &amp; HELP"


class PageText(HTMLParser):
    """All visible texts of a page (and placeholder / title / alt / aria-label), without <script>,
    <style> and anything inside translate="no"."""

    def __init__(self):
        super().__init__()
        self.texts, self.skip = [], []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("script", "style") or attrs.get("translate") == "no" or (self.skip and tag not in VOID):
            if tag not in VOID:
                self.skip.append(tag)
            return
        for name in ("placeholder", "title", "alt", "aria-label"):
            if attrs.get(name):
                self.texts.append(attrs[name])

    def handle_endtag(self, tag):
        if self.skip and self.skip[-1] == tag:
            self.skip.pop()

    def handle_data(self, data):
        text = " ".join(data.split())
        if text and not self.skip:
            self.texts.append(text)


VOID = {"br", "img", "input", "meta", "link", "hr", "source", "wbr", "col", "area", "base"}


def texts_of(html):
    parser = PageText()
    parser.feed(html)
    return parser.texts


def english_left(text, lang, english_texts, malay_words):
    """True if this text is (still) English - or escaped twice ("&amp;" shown on the page)."""
    if ESCAPED_TWICE.search(text):
        return True
    rest = KEEP_RE.sub(" ", text)
    if not LATIN_WORD.search(rest):
        return False
    if lang == "ckb":
        return True                              # Kurdish is written in Arabic letters
    # Malay is written in Latin letters: English left = the same text as on the English page,
    # with a word that is not used in the Malay translations (so "Video", "Status", "Model" are fine)
    return text in english_texts and any(w.lower() not in malay_words for w in LATIN_WORD.findall(rest))


# ---------------- the test server (copy of the database + simulated classroom) ----------------

def start_server():
    folder = tempfile.mkdtemp(prefix="sc_check_")
    copy = os.path.join(folder, "copy.db")
    if os.path.exists(config.REAL_DATABASE_PATH):
        shutil.copy(config.REAL_DATABASE_PATH, copy)
    if os.path.exists(copy):                             # privacy: the copy never keeps capture photos
        from web.capture_store import strip_photos
        strip_photos(copy)
    config.DATABASE_PATH = config.REAL_DATABASE_PATH = copy
    config.ALLOW_PHONE_ACCESS = True                  # so the "Open on your phone" card is checked too
    import app as dashboard
    from flask import redirect, session
    from core.demo import DemoEngine
    from database import db
    from web.history import SessionSaver
    from werkzeug.serving import make_server

    db.init_db()
    admin = next(u for u in db.list_users() if u["role"] == "Administrator")
    engine = DemoEngine(seed=1)
    engine.listener = dashboard.app.config["SAVER"] = SessionSaver()
    dashboard.app.config["ENGINE"] = engine
    classes = db.list_classes()
    if classes:
        engine.session_meta = {"teacher_id": classes[0]["teacher_id"], "class_id": classes[0]["id"]}
        engine.class_name = db.class_label(classes[0])
    engine.start_session()

    @dashboard.app.route("/_check/<lang>/<path:page>")
    def check_page(lang, page):
        """Signs in as the administrator (sees every page), chooses the language, opens the page."""
        if page == "login":
            session.clear()
        else:
            session["user_id"] = admin["id"]
            session["last_seen"] = time.time()
            db.set_language(admin["id"], lang)
        response = redirect("/" + page)
        response.set_cookie("cookie_notice", "")           # keep the cookie notice on screen (it is checked too)
        return dashboard.set_lang_cookie(response, lang)

    import logging
    logging.getLogger("werkzeug").setLevel(logging.ERROR)     # no line per request
    server = make_server("127.0.0.1", PORT, dashboard.app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, engine, folder


def dump(lang, page):
    """The page after its JavaScript ran (Edge headless --dump-dom)."""
    profile = tempfile.mkdtemp(prefix="sc_edge_")
    try:
        result = subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={profile}",
                                 "--virtual-time-budget=6000", "--dump-dom", f"http://127.0.0.1:{PORT}/_check/{lang}/{page}"],
                                capture_output=True, timeout=90)
        return result.stdout.decode("utf-8", "replace")
    finally:
        shutil.rmtree(profile, ignore_errors=True)


# ---------------- messages the Python code makes ----------------

def message_samples():
    """English messages made by the code (with example numbers), to check the translation."""
    from core import advisor, ai_assistant, lesson_summary
    from web import feedback, history, reports, security, evaluation
    samples = []
    s = {"seconds": 60, "long_seconds": 180, "students": 6, "engagement": 30, "low_share": 60, "engagement_before": 70,
         "students_at_start": 20, "shares": {"sad": .4, "fear": .2, "angry": .1, "disgust": .1, "happy": .1, "neutral": .7,
                                               "surprise": .4}, "long_shares": {"neutral": .7, "happy": .05, "surprise": .05}}
    samples += [rule(s) for rule in advisor.RULES.values() if rule(s)]
    s.update(engagement=90, low_share=5, engagement_before=60)
    samples += [advisor.rule_recovering(s), advisor.rule_engaged(s), advisor.evidence(s)]
    for emotion in advisor.STEADY_ACTIONS:
        s["shares"] = {e: (.9 if e == emotion else .01) for e in s["shares"]}
        insight = advisor.steady_insight(s, "", 0)
        samples += [insight["message"], *insight["actions"]]
    for advice in advisor.ADVICE.values():
        samples += [advice["title"], *advice["actions"]]
    numbers = {"top_emotions": {"sad": 30, "fear": 20, "angry": 10, "disgust": 10, "neutral": 50},
               "trend_last_5_min": "falling", "low_share_pct": 40, "minute_of_lesson": 35, "time_of_day": "14:00",
               "engagement_pct": 40}
    samples += [why for _, why in ai_assistant.situations(numbers)] + [t["action"] for t in ai_assistant.TIPS]
    samples.append(ai_assistant.standard_suggestions({**numbers, "top_emotions": {}, "trend_last_5_min": "steady",
                                                      "low_share_pct": 0, "minute_of_lesson": 1,
                                                      "time_of_day": "09:00"})[0]["why"])
    base = {"lesson_minutes": 45, "part_of_day": "morning", "avg_engagement_pct": 61, "start_engagement_pct": 70,
            "end_engagement_pct": 50, "lowest_minute": 31, "lowest_engagement_pct": 38, "alerts": 2,
            "top_emotions": {"sad": 30}, "tips_tried": [{"tip": "Ask the class a quick question.", "result": "helped"}]}
    for change in ({}, {"alerts": 1}, {"alerts": 0}, {"alerts": 0, "end_engagement_pct": 80},
                   {"alerts": 0, "end_engagement_pct": 70, "tips_tried": []}, {"lesson_minutes": 0},
                   {"tips_tried": [{"tip": "Ask the class a quick question.", "result": "no change"}]},
                   {"alerts": 0, "end_engagement_pct": 70, "tips_tried": [], "avg_engagement_pct": 70},
                   {"alerts": 0, "end_engagement_pct": 70, "tips_tried": [], "top_emotions": {}}):
        result = lesson_summary.code_summary({**base, **change})
        samples += [result["summary"], result["idea"]]
    lesson = {"avg_engagement": 40, "started_at": time.time() - 3 * 86400}
    samples += [reports.kind_sentence([], 0, None), reports.kind_sentence([lesson, {**lesson, "avg_engagement": 80}], 60, None),
                reports.kind_sentence([lesson], 40, 6), reports.kind_sentence([lesson], 40, -6),
                reports.kind_sentence([lesson], 40, 0), "Unknown teacher", "No class", *reports.DAY_NAMES]
    for code, text, tip in feedback.PROBLEMS:
        samples += [text, tip]
    samples += [feedback.check_feedback(d)[1] for d in ({}, {"problems": ["other"]}, {"problems": ["slow"], "severity": "x"})]
    samples += [security.password_problem(p, "a@b.c") for p in ("short", "longpassword", "a@b.c1234")]
    samples += [security.FORM_EXPIRED, *evaluation.SUS_QUESTIONS, *map(evaluation.sus_grade, (90, 75, 60, 40))]
    for text in ("x", "99"):
        try:
            evaluation.parse_minutes(text, 45)
        except ValueError as problem:
            samples.append(str(problem))
    session = {"started_at": time.time() - 3600, "ended_at": time.time(), "demo": 0, "alert_count": 3}
    samples += [history.session_label(session), history.session_label({**session, "ended_at": None, "alert_count": 1})]
    # Coach messages (core/coach.py) with example numbers
    samples += ["Engagement 38% ▼", "Engagement 61%", "Last 10 min: 64% → 52% ▼", "Last 10 min: 64% → 70% ▲",
                "3 min later: 40% → 41%", "2 of 4 students engaged ▼", "Last 10 min: now 2 of 4 students engaged",
                "3 min later: 3 of 4 students engaged ▲", "Back to 61% ▲ — it worked",
                "Back to 3 of 4 students engaged ▲ — it worked", "Keep this activity going.",
                "Engagement was 40% when you got the tip.", "Keep going - the class is with you.",
                "Engagement is 70% and not falling.", "Ask the class how they are doing.", "No faces in view yet",
                "Check that the camera can see the class.", "Signs of fatigue: 45 minutes without a break.",
                "Signs of fatigue: engagement has been falling for about 10 minutes (70% → 55%).",
                "Signs of fatigue: more faces look neutral or sad than 10 minutes ago (40% → 60%).",
                "Class engagement is 40% right now. It helped in your earlier lessons.",
                "Camera 0", "Video: lesson.mp4", "Student 07", "Class 1", "Demo classroom (simulated)",
                "Cannot open Camera 0. Check it is connected and not used by another app, or choose a video file / "
                "demo mode in Settings.", "Camera 0 sends no pictures.", "Camera 1 not found or used by another app.",
                "Camera 0 works (640x480).", "Video file · lesson.mp4", "Camera 0 · built-in webcam",
                "21 Oct 2026 · 09:02", "Mon 27 Oct"]
    samples += app_messages()
    return [m for m in samples if m]


def app_messages():
    """The messages in app.py (jsonify / flash / error), with example values in the {...} parts."""
    with open(os.path.join(PROJECT, "app.py"), encoding="utf-8") as f:
        source = f.read()
    examples = {"role": "Teacher", "name": "Sarah", "camera": "Camera 0", "problem": "Unknown camera or video.",
                "code": "CSC584", "grade": "Good", "score": "72.5"}

    def example(match):
        expr = match.group(1)
        return next((value for word, value in examples.items() if word in expr), "5")

    found = []
    for match in re.finditer(r'(?:"message":\s*|error = |flash\()(f?)"([^"]{8,})"(?:\s*\n\s*(f?)"([^"]*)")?', source):
        text = re.sub(r"\{([^}]*)\}", example, match.group(2) + (match.group(4) or ""))
        if not text.endswith(" the running session"):        # built from 2 parts (both are checked below)
            found.append(text)
    found += ["Camera 0 is in use by the running session and works.",
              "Camera 0 is in use by the running session but sends no pictures."]
    return found


def main():
    if not os.path.exists(EDGE):
        print("Microsoft Edge was not found:", EDGE)
        return 1
    from web import i18n
    i18n.load(force=True)
    server, engine, folder = start_server()
    try:
        print("Waiting 25 s so the simulated class has advice and a Coach message ...")
        time.sleep(25)
        engine.coach_ask()                                   # F9: a Coach message in the banner
        problems = 0
        malay_words = {w.lower() for text in i18n.load()["ms"].values() for w in LATIN_WORD.findall(text)}
        for page in PAGES:
            english = set(texts_of(dump("en", page)))
            broken = sorted(t for t in english if ESCAPED_TWICE.search(t))      # the English page itself
            problems += len(broken)
            print(f"en   {page:24} {'OK' if not broken else str(len(broken)) + ' text(s) escaped twice'}")
            for text in broken:
                print("        -", text[:140])
            for lang in ("ckb", "ms"):
                left = sorted({t for t in texts_of(dump(lang, page)) if english_left(t, lang, english, malay_words)})
                problems += len(left)
                print(f"{lang:4} {page:24} {'OK' if not left else str(len(left)) + ' English text(s) left'}")
                for text in left:
                    print("        -", text[:140])
        print("\nMessages made by the Python code:")
        samples = sorted(set(message_samples()))
        for lang in ("ckb", "ms"):
            left = [m for m in samples if english_left(i18n.translate(m, lang), lang, {m}, malay_words)]
            problems += len(left)
            print(f"{lang:4} {len(samples)} messages: {'OK' if not left else str(len(left)) + ' still English'}")
            for text in left:
                print("        -", text[:140])
        print(f"\nEnglish left over: {problems}")
        return 0 if problems == 0 else 1
    finally:
        engine.stop_session()
        server.shutdown()
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
