# ============================================================
# SMART CLASSROOM - diagrams for Chapter 4 (architecture, use cases, flowcharts, ERD, sequence, CNN)
#   python tools\evaluation\chapter4_diagrams.py   -> results\chapter4\for_report\diagram_*.png (300 dpi, white background)
# The labels use the real values of config.py and the real table names of the database (read only).
# ============================================================

import json
import os
import sqlite3
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                                                    # noqa: E402
from matplotlib.patches import Ellipse, FancyArrowPatch, FancyBboxPatch, Polygon, Rectangle   # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
import config                                                                       # noqa: E402

OUT = os.path.join(ROOT, "results", "chapter4", "for_report")
PURPLE, GOLD, GREY, LIGHT, PALE_GOLD, DARK = "#4B2E83", "#C9A227", "#6B7280", "#EEE8F8", "#FBF3DC", "#1F1F2E"
GREEN, RED = "#E3F4EC", "#FBE6DC"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9})


def canvas(w, h):
    fig, ax = plt.subplots(figsize=(w, h))
    ax.set_xlim(0, w * 10)
    ax.set_ylim(0, h * 10)
    ax.axis("off")
    return fig, ax


def save(fig, name):
    os.makedirs(OUT, exist_ok=True)
    fig.savefig(os.path.join(OUT, name), dpi=300, facecolor="white", bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)
    print("saved", name)


def box(ax, x, y, w, h, text, fill=LIGHT, edge=PURPLE, size=8.5, bold_first=True, round_=True, lw=1.2):
    """Box with its LOWER-LEFT corner at (x, y). First line bold."""
    style = "round,pad=0.02,rounding_size=1.2" if round_ else "square,pad=0.02"
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=style, fc=fill, ec=edge, lw=lw))
    lines = text.split("\n")
    if bold_first and len(lines) > 1:
        ax.text(x + w / 2, y + h - 1.6, lines[0], ha="center", va="top", fontsize=size, fontweight="bold", color=DARK)
        ax.text(x + w / 2, y + h - 1.6 - size * 0.42, "\n".join(lines[1:]), ha="center", va="top", fontsize=size - 1,
                color=DARK, linespacing=1.25)
    else:
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=size,
                fontweight="bold" if bold_first else "normal", color=DARK, linespacing=1.25)
    return (x, y, w, h)


def arrow(ax, p, q, text=None, color=PURPLE, style="-|>", ls="-", size=7.5, offset=(0, 1.2), rad=0.0):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle=style, mutation_scale=11, color=color, lw=1.2, linestyle=ls,
                                 connectionstyle=f"arc3,rad={rad}"))
    if text:
        ax.text((p[0] + q[0]) / 2 + offset[0], (p[1] + q[1]) / 2 + offset[1], text, ha="center", va="bottom",
                fontsize=size, color=GREY)


def diamond(ax, cx, cy, w, h, text, size=7.8):
    ax.add_patch(Polygon([(cx, cy + h / 2), (cx + w / 2, cy), (cx, cy - h / 2), (cx - w / 2, cy)], closed=True,
                         fc=PALE_GOLD, ec=GOLD, lw=1.2))
    ax.text(cx, cy, text, ha="center", va="center", fontsize=size, color=DARK, linespacing=1.2)


def terminal(ax, cx, cy, w, h, text, size=8.5):
    ax.add_patch(FancyBboxPatch((cx - w / 2, cy - h / 2), w, h, boxstyle="round,pad=0.02,rounding_size=%s" % (h / 2),
                                fc=PURPLE, ec=PURPLE))
    ax.text(cx, cy, text, ha="center", va="center", fontsize=size, color="white", fontweight="bold")


def proc(ax, cx, cy, w, h, text, size=7.8, fill=LIGHT):
    ax.add_patch(FancyBboxPatch((cx - w / 2, cy - h / 2), w, h, boxstyle="round,pad=0.02,rounding_size=0.8",
                                fc=fill, ec=PURPLE, lw=1.1))
    ax.text(cx, cy, text, ha="center", va="center", fontsize=size, color=DARK, linespacing=1.2)


# =====================================================================================================
def architecture():
    fig, ax = canvas(16, 9.2)
    ax.text(80, 89, "System architecture - AI-Based Smart Classroom Monitoring System", ha="center", fontsize=12,
            fontweight="bold", color=PURPLE)
    # top row: camera loop (memory only)
    ax.add_patch(Rectangle((2, 52), 156, 30, fc="#FAFAFD", ec=GREY, ls="--", lw=1))
    ax.text(4, 79.5, "Camera engine (background thread) - pictures are processed in memory only and discarded",
            fontsize=8.5, color=GREY, style="italic")
    w, h, y = 21, 16, 57
    xs = [4, 29, 54, 79, 104, 129]
    texts = [
        f"Camera\nW6 USB webcam\n{config.CAMERA_RESOLUTION[0]}×{config.CAMERA_RESOLUTION[1]}\n~10 FPS camera input",
        f"Face detection\nYuNet (OpenCV)\n+ top tiles every {config.TILE_EVERY_N_SECONDS:.0f} s\nfaces ≥ {config.MIN_FACE_SIZE_COUNT} px",
        "Tracking + head\nanonymous IDs (S01…)\nyaw / pitch from\n5 YuNet points",
        f"Face → 48×48 grey\nalignment, quality gate\n(dark / blurred)\nCNN every {config.CNN_EVERY_N_FRAMES}th picture",
        f"CNN v3 + v6b\nweights by head turn\n(v3 {config.TUNED_FRONTAL_WEIGHT_V3} / {config.TUNED_SIDE_WEIGHT_V3})\nmirror + temperature\n+ bias per emotion",
        f"Filters\nEMA smoothing {config.EMA_SECONDS:.0f} s\nside > {config.SIDE_FACE_YAW}°: \"?\" ×{config.SIDE_FACE_WEIGHT}\nfar 20–35 px: ×{config.FAR_FACE_WEIGHT}",
    ]
    for x, t in zip(xs, texts):
        box(ax, x, y, w, h, t, size=8)
    for a, b in zip(xs[:-1], xs[1:]):
        arrow(ax, (a + w, y + h / 2), (b, y + h / 2))
    # bottom row: engagement -> SQLite -> Flask -> users
    yb, hb = 12, 24
    box(ax, 120, yb, 36, hb, "Engagement + decisions\nemotion → High / Medium / Low\nclass engagement %, low share %\n"
        f"alert: low > {config.ALERT_THRESHOLD}% for {config.ALERT_TRIGGER_SECONDS} s\ninstant banner, learning states,\n"
        "AI Coach (every 30 s), F9", size=8, fill=PALE_GOLD, edge=GOLD)
    arrow(ax, (xs[-1] + w / 2, y), (138, yb + hb))
    box(ax, 80, yb, 32, hb, "SQLite database\nnumbers only: lessons, per-second\nand per-minute records, alerts,\n"
        "reports, accounts (bcrypt)\noptional: encrypted face crop\n(Fernet, deleted ≤ 7 days)", size=8)
    arrow(ax, (120, yb + 5), (112, yb + 5))
    ax.text(116, yb + 1.2, "saved\nevery 1 s", ha="center", fontsize=7, color=GREY)
    box(ax, 41, yb, 32, hb, "Flask web dashboard\n(Waitress server)\nLive Monitor, Alerts, Records,\nReports, Review, AI Model,\n"
        "Setup, Health, Settings\n/api/live every 1 s, MJPEG stream", size=8)
    arrow(ax, (80, yb + hb / 2), (73, yb + hb / 2))
    arrow(ax, (138, yb + hb), (60, yb + hb), "live numbers + stream from memory", ls="--", rad=0.25, offset=(0, 3))
    box(ax, 3, yb + 13, 30, 11, "Lecturer (Teacher)\nown classes: monitor, review,\nrecords, weekly summary", size=7.8,
        fill="white")
    box(ax, 3, yb, 30, 11, "Head of Department (Admin)\nall classes: consent, accounts,\ndepartment report, health",
        size=7.8, fill="white")
    arrow(ax, (41, yb + 18.5), (33, yb + 18.5), style="<|-|>")
    arrow(ax, (41, yb + 5.5), (33, yb + 5.5), style="<|-|>")
    ax.text(18, yb - 4, "browser on the laptop or LAN (QR)", ha="center", fontsize=7.5, color=GREY)
    save(fig, "diagram_13_system_architecture.png")


# =====================================================================================================
def use_cases():
    fig, ax = canvas(14, 10)
    ax.text(70, 97, "Use case diagram", ha="center", fontsize=12, fontweight="bold", color=PURPLE)
    ax.add_patch(Rectangle((30, 3), 80, 89, fc="#FCFBFE", ec=PURPLE, lw=1.3))
    ax.text(70, 89.5, "Smart Classroom Monitoring System", ha="center", fontsize=9.5, fontweight="bold", color=PURPLE)

    def actor(x, y, name):
        ax.add_patch(plt.Circle((x, y + 9), 2.2, fc="white", ec=DARK, lw=1.2))
        ax.plot([x, x], [y + 6.8, y + 1], color=DARK, lw=1.2)
        ax.plot([x - 3.5, x + 3.5], [y + 5, y + 5], color=DARK, lw=1.2)
        ax.plot([x, x - 3], [y + 1, y - 3.5], color=DARK, lw=1.2)
        ax.plot([x, x + 3], [y + 1, y - 3.5], color=DARK, lw=1.2)
        ax.text(x, y - 6.5, name, ha="center", fontsize=8.5, fontweight="bold")

    lecturer_cases = ["Log in (role from account)", "Start / stop lesson", "Monitor live engagement",
                      "Get alerts, instant banner\nand AI Coach tips (F9)", "Review captures (Yes / No)",
                      "View Records and lesson report", "Export report as PDF", "View my weekly summary",
                      "Set up camera / Settings"]
    admin_cases = ["Manage teachers and classes", "Switch capture consent\nand allowed classes",
                   "View department weekly report", "View status of every capture", "System health and LAN mode (QR)"]
    actor(14, 60, "Lecturer\n(Teacher)")
    actor(126, 40, "Head of Department\n(Administrator)")
    ys = [82 - i * 8.6 for i in range(len(lecturer_cases))]
    for y, t in zip(ys, lecturer_cases):
        ax.add_patch(Ellipse((50, y), 33, 7.2, fc=LIGHT, ec=PURPLE, lw=1))
        ax.text(50, y, t, ha="center", va="center", fontsize=7.3)
        ax.plot([18, 33.5], [63, y], color=GREY, lw=0.7)
    ya = [72 - i * 11 for i in range(len(admin_cases))]
    for y, t in zip(ya, admin_cases):
        ax.add_patch(Ellipse((92, y), 30, 7.8, fc=PALE_GOLD, ec=GOLD, lw=1))
        ax.text(92, y, t, ha="center", va="center", fontsize=7.3)
        ax.plot([122, 107], [43, y], color=GREY, lw=0.7)
    ax.text(70, 5.5, "The head of department can also log in, view Records / lesson reports, export PDF and change "
            "Settings (all classes).", ha="center", fontsize=7.2, color=GREY)
    save(fig, "diagram_14_use_case.png")


# =====================================================================================================
def lesson_flow():
    fig, ax = canvas(11, 16)
    ax.text(55, 157, "Flowchart of a lesson", ha="center", fontsize=12, fontweight="bold", color=PURPLE)
    cx = 40
    terminal(ax, cx, 148, 30, 6, "Start")
    proc(ax, cx, 138, 40, 7, "Log in (email + password, bcrypt)\nrole read from the account")
    diamond(ax, cx, 126, 38, 11, "Role?")
    proc(ax, 88, 126, 26, 8, "Head of Department:\nDepartment report /\nother admin pages", size=7.3)
    proc(ax, cx, 113, 44, 8, "Live Monitor: choose class + activity,\ntick \"capture\" (optional), Start lesson")
    diamond(ax, cx, 100, 38, 11, "\"Students were\ninformed\" ticked?")
    proc(ax, 88, 100, 24, 7, "Refused with\na message", size=7.3, fill=RED)
    proc(ax, cx, 86, 46, 9, f"Detection loop (every picture): YuNet → track →\nhead direction; CNN every {config.CNN_EVERY_N_FRAMES}th picture "
         "→\nsmoothing → engagement level per student")
    proc(ax, cx, 72, 46, 8, "Every 1 s: class numbers saved (SQLite)\nand shown (/api/live); camera stream from memory")
    diamond(ax, cx, 58, 40, 12, f"Low share > {config.ALERT_THRESHOLD}%\nfor {config.ALERT_TRIGGER_SECONDS} s?")
    proc(ax, 90, 58, 26, 8, "Alert banner +\nAI Coach tip; saved", size=7.3, fill=PALE_GOLD)
    proc(ax, cx, 44, 46, 9, "In parallel: instant banner (fast rise), AI Coach\nevery 30 s, F9 answer on request,"
         "\ncapture check (see capture flowchart)", size=7.4, fill=PALE_GOLD)
    diamond(ax, cx, 30, 34, 11, "Stop lesson\npressed?")
    proc(ax, cx, 17, 44, 8, "Summary saved (numbers only); pictures\nand anonymous IDs dropped")
    terminal(ax, cx, 6, 36, 6, "Lesson report opens")
    for a, b in ((148 - 3, 138 + 3.5), (138 - 3.5, 126 + 5.5), (126 - 5.5, 113 + 4), (113 - 4, 100 + 5.5),
                 (100 - 5.5, 86 + 4.5), (86 - 4.5, 72 + 4), (72 - 4, 58 + 6), (58 - 6, 44 + 4.5), (44 - 4.5, 30 + 5.5),
                 (30 - 5.5, 17 + 4), (17 - 4, 6 + 3)):
        arrow(ax, (cx, a), (cx, b))
    ax.text(cx + 1.5, 119, "Teacher", fontsize=7.3, color=GREY)
    arrow(ax, (cx + 19, 126), (75, 126), "Admin", offset=(0, 0.6))
    arrow(ax, (cx + 19, 100), (76, 100), "no", offset=(0, 0.6))
    ax.text(cx + 1.5, 93, "yes", fontsize=7.3, color=GREY)
    arrow(ax, (cx + 20, 58), (77, 58), "yes", offset=(0, 0.6))
    ax.text(cx + 1.5, 51, "no / after the alert", fontsize=7.3, color=GREY)
    ax.text(cx + 1.5, 23, "yes", fontsize=7.3, color=GREY)
    # loop back from "Stop?" no -> detection loop
    ax.plot([cx - 17, 8, 8], [30, 30, 86], color=PURPLE, lw=1.2)
    arrow(ax, (8, 86), (cx - 23, 86))
    ax.text(9.5, 58, "no: next picture", fontsize=7.3, color=GREY, rotation=90)
    save(fig, "diagram_15_lesson_flowchart.png")


# =====================================================================================================
def capture_flow():
    fig, ax = canvas(12, 18)
    ax.text(60, 177, "Flowchart of the capture decision (critical emotion capture, optional)", ha="center",
            fontsize=11.5, fontweight="bold", color=PURPLE)
    cx, nox = 42, 96
    items = [
        ("d", 156, "Gate 1: department switch ON?\n(head of department, after\nwritten consent)"),
        ("d", 141, "Gate 2: \"Capture allowed\"\nfor this class?"),
        ("d", 127, "Gate 3: lecturer ticked capture\nfor this lesson?"),
        ("d", 112, "New read is a negative emotion?\n(sad, angry, fear, disgust)"),
        ("d", 97, f"Face usable? turned ≤ {config.CAPTURE_MAX_TURN_DEGREES}°,\n≥ {config.CAPTURE_MIN_FACE_PX} px, not dark / blurred"),
        ("d", 82, f"Confidence > threshold?\n(start {config.CAPTURE_MIN_CONFIDENCE}, +{config.CAPTURE_NO_STEP} per \"No\",\n"
                  f"max {config.CAPTURE_THRESHOLD_MAX})"),
        ("d", 67, f"{config.CAPTURE_READS_NEEDED} of the last {config.CAPTURE_READS_WINDOW} reads = same emotion\n"
                  f"within {config.CAPTURE_READS_MAX_AGE} s?"),
        ("d", 52, f"Cooldown {config.CAPTURE_FACE_COOLDOWN_SECONDS} s for this face passed\nand < {config.CAPTURE_MAX_PER_LESSON} captures in the lesson?"),
    ]
    reasons = ["no capture", "no capture", "no capture", "nothing kept", "\"why not\": dark /\nblurred / turned / far",
               "\"why not\": confidence\ntoo low", "\"why not\": waiting\nfor a second read", "\"why not\": cooldown /\nlimit"]
    terminal(ax, cx, 169, 34, 5, "Read of one anonymous face")
    prev = 166.5
    for (kind, y, text), why in zip(items, reasons):
        arrow(ax, (cx, prev), (cx, y + 6))
        diamond(ax, cx, y, 50, 12, text, size=7.1)
        arrow(ax, (cx + 25, y), (nox - 11, y), "no", offset=(0, 0.5))
        proc(ax, nox, y, 22, 7, why, size=7, fill=RED)
        prev = y - 6
    ax.text(cx + 1.5, 44, "yes", fontsize=7.3, color=GREY)
    steps = [(36, f"Best face crop of the last {config.CAPTURE_BUFFER_SECONDS:.0f} s ({config.CAPTURE_SIZE_PX}×"
                  f"{config.CAPTURE_SIZE_PX} px)\nencrypted (Fernet) → status \"pending\"; audit log"),
             (24, "Lecturer reviews (password again, photo blurred until \"Show\",\nevery view logged)")]
    for y, t in steps:
        arrow(ax, (cx, prev), (cx, y + 4.5))
        proc(ax, cx, y, 58, 8, t, size=7.3, fill=PALE_GOLD)
        prev = y - 4
    diamond(ax, cx, 12, 26, 8, "Answer?", size=7.6)
    arrow(ax, (cx, prev), (cx, 16))
    proc(ax, 19, 3.5, 32, 6, "Yes → accepted: lecturer + head\nsee it until day 7", size=6.9, fill=GREEN)
    proc(ax, 70, 3.5, 34, 6, f"No → photo deleted at once;\nthis emotion's threshold +{config.CAPTURE_NO_STEP}", size=6.9, fill=RED)
    arrow(ax, (cx - 13, 12), (19, 6.5))
    arrow(ax, (cx + 13, 12), (70, 6.5))
    proc(ax, 104, 24, 30, 13, f"Every start + once a day:\nphotos past {config.RETENTION_DAYS} days deleted\n(pending → expired,\n"
         "accepted → photo removed);\nnumbers + audit log stay", size=6.9)
    save(fig, "diagram_16_capture_flowchart.png")


# =====================================================================================================
def erd():
    schema = json.load(open(SCHEMA, encoding="utf-8"))["tables"]
    implied = {("sessions", "teacher_id"): "users", ("sessions", "class_id"): "classes",
               ("session_summary", "teacher_id"): "users", ("session_summary", "class_id"): "classes",
               ("feedback", "class_id"): "classes", ("weekly_sentences", "teacher_id"): "users",
               ("weekly_sentences", "class_id"): "classes", ("lesson_consent", "class_id"): "classes",
               ("real_class_checks", "user_id"): "users", ("sus_answers", "user_id"): "users",
               ("observer_ratings", "user_id"): "users"}
    layout = {  # table -> (column, row) in a grid
        "users": (0, 0), "classes": (1, 0), "sessions": (2, 1), "settings": (4, 0), "login_events": (5, 0),
        "feedback": (0, 1), "emotion_priority": (5, 1), "capture_calibration": (4, 1),
        "records": (0, 2), "session_minutes": (1, 2), "session_summary": (2, 2), "alerts": (3, 2), "insights": (4, 2),
        "alert_suggestions": (5, 2),
        "tip_feedback": (0, 3), "lesson_summaries": (1, 3), "coach_messages": (2, 3), "coach_checks": (3, 3),
        "coach_tip_feedback": (4, 3), "instant_alerts": (5, 3),
        "lesson_consent": (0, 4), "critical_captures": (1, 4), "capture_audit_log": (2, 4),
        "capture_review_numbers": (3, 4), "capture_cleanup_log": (4, 4), "weekly_sentences": (5, 4),
        "real_class_checks": (3, 0), "observer_ratings": (3, 1), "sus_answers": (1, 1),
    }
    cw, rh = 40, 44
    fig, ax = plt.subplots(figsize=(24, 22))
    ax.set_xlim(-2, 6 * cw + 2)
    ax.set_ylim(-5 * rh + 2, 12)
    ax.axis("off")
    ax.text(3 * cw, 9, "Entity-relationship diagram of the SQLite database (29 tables)", ha="center", fontsize=16,
            fontweight="bold", color=PURPLE)
    pos = {}
    for name, (c, r) in layout.items():
        cols = schema[name]["columns"]
        x, ytop = c * cw + 1, -r * rh
        height = 3.4 + 1.55 * len(cols)
        fill = PALE_GOLD if name in ("users", "classes", "sessions", "critical_captures") else LIGHT
        ax.add_patch(Rectangle((x, ytop - height), cw - 4, height, fc="white", ec=PURPLE, lw=1.1))
        ax.add_patch(Rectangle((x, ytop - 3.2), cw - 4, 3.2, fc=fill, ec=PURPLE, lw=1.1))
        ax.text(x + 1, ytop - 1.6, name, va="center", fontsize=9, fontweight="bold", color=DARK)
        fk_cols = {f["column"] for f in schema[name]["foreign_keys"]} | {c2 for (t, c2) in implied if t == name}
        for i, col in enumerate(cols):
            mark = "PK " if col["pk"] else ("FK " if col["name"] in fk_cols else "   ")
            ax.text(x + 1, ytop - 4.6 - 1.55 * i, f"{mark}{col['name']}", fontsize=6.6, family="DejaVu Sans Mono",
                    color=PURPLE if mark.strip() else DARK, va="center")
            ax.text(x + cw - 5, ytop - 4.6 - 1.55 * i, col["type"] or "", fontsize=6, ha="right", color=GREY,
                    va="center")
        pos[name] = (x, ytop, cw - 4, height)
    links = [(n, f["column"], f["ref_table"], False) for n, t in schema.items() for f in t["foreign_keys"]]
    links += [(t, c, ref, True) for (t, c), ref in implied.items()]
    for child, col, parent, dashed in links:
        if child not in pos or parent not in pos:
            continue
        cx_, cy_, cw_, ch_ = pos[child]
        px_, py_, pw_, ph_ = pos[parent]
        p = (px_ + pw_ / 2, py_ - ph_ if py_ - ph_ > cy_ else py_)
        q = (cx_ + cw_ / 2, cy_ if py_ - ph_ > cy_ else cy_ - ch_)
        ax.add_patch(FancyArrowPatch(p, q, arrowstyle="-|>", mutation_scale=9, lw=0.55,
                                     color=GOLD if dashed else PURPLE, linestyle="--" if dashed else "-",
                                     connectionstyle="arc3,rad=0.08", alpha=0.45, zorder=0))
    ax.text(0, -5 * rh + 4, "Arrow = one parent row (arrow tail) has many child rows (arrow head).  Solid purple: "
            "declared FOREIGN KEY.  Dashed gold: link used by the code (id column, not declared).  PK = primary key, "
            "FK = foreign key.  Highlighted: core tables.", fontsize=9, color=GREY)
    save(fig, "diagram_17_erd.png")


# =====================================================================================================
def sequence():
    fig, ax = canvas(15, 12.5)
    ax.text(75, 122, "Sequence diagram - live monitoring", ha="center", fontsize=12, fontweight="bold", color=PURPLE)
    names = ["Lecturer\n(browser)", "Flask app\n(app.py)", "Camera engine\n(thread)", "YuNet + CNN\nv3 + v6b",
             "SQLite\ndatabase"]
    xs = [12, 44, 76, 106, 136]
    for x, n in zip(xs, names):
        box(ax, x - 11, 108, 22, 9, n, size=8, bold_first=False, fill=LIGHT if x != 12 else PALE_GOLD)
        ax.plot([x, x], [5, 108], color=GREY, lw=0.8, ls="--")
    msgs = [
        (0, 1, 102, "POST /login (email, password)"), (1, 4, 98, "check bcrypt hash, role"),
        (1, 0, 94, "redirect by role → GET /live", True),
        (0, 1, 88, "POST /api/session/start (class, activity, capture)"),
        (1, 4, 84, "insert session, lesson_consent"), (1, 2, 80, "start_session(): camera opens"),
    ]
    loop_msgs = [
        (2, 3, 70, "frame: detect faces + 5 points"), (3, 2, 66, "boxes, yaw / pitch", True),
        (2, 3, 62, f"every {config.CNN_EVERY_N_FRAMES}th frame: 48×48 faces → probabilities"),
        (3, 2, 58, "7 probabilities per face", True),
        (2, 2, 54, "smoothing → engagement, alert, Coach"), (2, 4, 50, "every 1 s: record (numbers only)"),
        (0, 1, 45, "GET /api/live (every 1 s)"), (1, 2, 41, "snapshot()"), (1, 0, 37, "JSON: numbers + tips", True),
        (0, 1, 33, "GET /video_feed (MJPEG)"), (1, 0, 29, "JPEG frames from memory (never saved)", True),
    ]
    end_msgs = [(0, 1, 20, "POST /api/session/stop"), (1, 2, 16, "stop_session()"),
                (2, 4, 12, "summary + per-minute numbers"), (1, 0, 8, "report_url → GET /report/<id>", True)]
    for m in msgs + loop_msgs + end_msgs:
        a, b, y, text = m[:4]
        back = len(m) > 4
        if a == b:
            ax.add_patch(FancyArrowPatch((xs[a], y + 1.5), (xs[a], y - 1.5), arrowstyle="-|>", mutation_scale=9,
                                         connectionstyle="arc3,rad=-1.2", color=PURPLE, lw=1))
            ax.text(xs[a] + 4, y, text, fontsize=7.3, va="center", color=DARK)
            continue
        arrow(ax, (xs[a], y), (xs[b], y), color=GREY if back else PURPLE, ls="--" if back else "-")
        ax.text((xs[a] + xs[b]) / 2, y + 0.6, text, ha="center", va="bottom", fontsize=7.2, color=DARK)
    ax.add_patch(Rectangle((2, 26), 146, 49, fill=False, ec=GOLD, lw=1.2))
    ax.text(3, 73.3, "loop  [while the lesson runs]", fontsize=7.8, color="#8A6D00", fontweight="bold")
    save(fig, "diagram_18_sequence_live_monitoring.png")


# =====================================================================================================
def cnn():
    layers = json.load(open(LAYERS, encoding="utf-8"))["v6b"]
    total = json.load(open(LAYERS, encoding="utf-8"))["v6b"]["total_params"]
    fig, ax = canvas(17, 7.6)
    ax.text(85, 73, f"CNN architecture of v6-arch / v6b (input 48×48×1, {total:,} parameters)", ha="center",
            fontsize=12, fontweight="bold", color=PURPLE)
    by = {l["name"]: l for l in layers["layers"]}

    def params(names):
        return sum(by[n]["params"] for n in names)

    blocks = [
        ("Input", "48×48×1\ngrey face, 0–1", None, "white"),
        ("Block 1", "2 × Conv 3×3, 32\n+ BatchNorm, ReLU\nMaxPool 2×2\nDropout 0.2\n→ 24×24×32",
         params(["conv2d", "batch_normalization", "conv2d_1", "batch_normalization_1"]), LIGHT),
        ("Block 2", "2 × Conv 3×3, 64\n+ BatchNorm, ReLU\nMaxPool 2×2\nDropout 0.25\n→ 12×12×64",
         params(["conv2d_2", "batch_normalization_2", "conv2d_3", "batch_normalization_3"]), LIGHT),
        ("Block 3", "2 × Conv 3×3, 128\n+ BatchNorm, ReLU\nMaxPool 2×2\nDropout 0.3\n→ 6×6×128",
         params(["conv2d_4", "batch_normalization_4", "conv2d_5", "batch_normalization_5"]), LIGHT),
        ("Block 4", "2 × Conv 3×3, 256\n+ BatchNorm, ReLU\nMaxPool 2×2\nDropout 0.35\n→ 3×3×256",
         params(["conv2d_6", "batch_normalization_6", "conv2d_7", "batch_normalization_7"]), LIGHT),
        ("SE attention", "squeeze: GAP → 256\nDense 16 (ReLU)\nDense 256 (sigmoid)\nscale the 256 maps\n→ 3×3×256",
         params(["se_reduce", "se_expand"]), PALE_GOLD),
        ("Head", "GlobalAvgPool → 256\nDense 256 (ReLU)\nBatchNorm\nDropout 0.5",
         params(["dense_wide", "batch_normalization_wide"]), PALE_GOLD),
        ("Output", "Dense 7, softmax\nangry … surprise", params(["emotion"]), "white"),
    ]
    w, gap, y, h = 18.2, 2.6, 26, 25
    for i, (title, text, p, fill) in enumerate(blocks):
        x = 2 + i * (w + gap)
        box(ax, x, y, w, h, f"{title}\n{text}", fill=fill, edge=GOLD if fill == PALE_GOLD else PURPLE, size=8.4)
        if p is not None:
            ax.text(x + w / 2, y - 3, f"{p:,} parameters", ha="center", fontsize=7.4, color=GREY)
        if i:
            arrow(ax, (x - gap, y + h / 2), (x, y + h / 2))
    ax.text(2, 7, "Blocks 1–4 are the same as v3 / v4b (copied weights). New in v6-arch: the Squeeze-and-Excitation block "
            "(Hu et al., 2018) and the wider head (256 units, dropout 0.5; v3: 128 units, dropout 0.4). v6b = v6-arch "
            "trained further with KDEF 90° faces.", fontsize=8, color=GREY, wrap=True)
    save(fig, "diagram_19_cnn_v6b.png")


SCHEMA = sys.argv[1] if len(sys.argv) > 1 else None
LAYERS = sys.argv[2] if len(sys.argv) > 2 else None

if __name__ == "__main__":
    architecture()
    use_cases()
    lesson_flow()
    capture_flow()
    if SCHEMA:
        erd()
    sequence()
    if LAYERS:
        cnn()
