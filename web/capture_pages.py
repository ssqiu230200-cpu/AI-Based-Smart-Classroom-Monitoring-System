# ============================================================
# SMART CLASSROOM - Critical emotion capture: the Review captures + Accepted cases pages (Step 4)
#
#   /review                     lecturer: own classes only, head of department: all. Yes / No / Delete now
#   /accepted                   head of department only: accepted cases of the last 7 days, "Feedback given"
#   /captures/<id>/photo        the photo, from memory only: blurred by default, sharp with ?show=1 (logged)
#   /api/captures/<id>/...      review (Yes / No), delete now, feedback given
#
# Checked on EVERY request (not only hidden on the page):
#   - the feature is on (otherwise 404); Viewer accounts never (403)
#   - a photo: pending = only the lecturer of that class; accepted = the lecturer and the head of
#     department; rejected = deleted at once (403 / 404 otherwise). Every sharp view is in the audit log
#   - the password was entered again in the last 15 minutes, and there was activity in the last 5 minutes
#   - photos only on the classroom computer itself: never online (tunnel) or on a phone (numbers only)
#   - photos are sent with "no-store" (never kept by the browser) and a watermark (viewer name + time)
# For student support and feedback only - not for marks or discipline.
# ============================================================

import math
import time
from datetime import datetime, timezone

import cv2
import numpy as np
from flask import Response, abort, g, jsonify, redirect, render_template, request, session, url_for

import config
from core import capture_rules
from web import capture_store, online
from database import db
from web.security import login_limiter

STATUS_PILLS = {"pending": "medium", "accepted": "high", "rejected": "", "expired": "", "deleted_on_request": ""}


# ---------------- who may see what ----------------

def on_classroom_computer():
    """True only on the laptop itself (127.0.0.1) - not through the online link and not from a phone."""
    return not g.get("remote") and request.remote_addr in ("127.0.0.1", "::1")


def can_see(capture):
    """Numbers / actions: the lecturer of that class, or the head of department."""
    return capture is not None and (db.is_admin(g.user) or capture["teacher_id"] == g.user["id"])


def can_see_photo(capture):
    """The PHOTO (rule of 2026-11-23):
       pending  -> only the lecturer of that class
       accepted -> the lecturer AND the head of department (until the 7-day deletion)
       rejected -> nobody (the photo was deleted at once)"""
    if capture is None or not capture["has_photo"]:
        return False
    if capture["teacher_id"] == g.user["id"]:
        return True
    return db.is_admin(g.user) and capture["status"] == "accepted"


def own_scope():
    """None = all captures (head of department), else only this lecturer's."""
    return None if db.is_admin(g.user) else g.user["id"]


def check_feature():
    if not capture_rules.is_enabled():
        abort(404)
    if db.is_viewer(g.user):
        abort(403)


def unlocked():
    """Password entered again in the last 15 minutes AND activity here in the last 5 minutes."""
    now = time.time()
    return (now - session.get("capture_auth_at", 0) < config.CAPTURE_REAUTH_MINUTES * 60
            and now - session.get("capture_seen_at", 0) < config.CAPTURE_IDLE_MINUTES * 60)


def touch():
    session["capture_seen_at"] = time.time()


def guarded_api(capture_id):
    """Common checks for the /api/captures/<id>/... addresses. Returns (capture, error response)."""
    check_feature()
    if not unlocked():
        return None, (jsonify({"ok": False, "locked": True, "message": "Please enter your password again."}), 403)
    capture = capture_store.get_capture(capture_id)
    if capture is None:
        abort(404)
    if not can_see(capture):
        abort(403)
    touch()
    return capture, None


# ---------------- what the pages show ----------------

def local_time(utc_text, fmt="%d %b %Y · %H:%M"):
    return datetime.strptime(utc_text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone().strftime(fmt)


def days_left(delete_after):
    """Whole days until the photo is deleted, rounded UP (6.2 days left -> 7, 0.3 days -> 1)."""
    left = datetime.strptime(delete_after, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) - datetime.now(timezone.utc)
    return max(0, math.ceil(left.total_seconds() / 86400))


def card(row):
    """One capture for the page: numbers and text only (the photo is loaded separately)."""
    return {"id": row["id"], "anon_id": row["anon_id"], "emotion": row["emotion"],
            "confidence": round(100 * row["confidence"]), "severity": row["severity"],
            "time": local_time(row["captured_at"]), "status": row["status"], "pill": STATUS_PILLS[row["status"]],
            "has_photo": bool(row["has_photo"]), "days_left": days_left(row["delete_after"]),
            "feedback_given": bool(row["feedback_given"]),
            "position": row["position"] if "position" in row.keys() else None}       # e.g. "front-left"


def status_rows(rows, lesson_names, class_names):
    """Head of department: the status of EVERY capture (no photo): class, date, time, emotion, status,
    who reviewed it, and whether the photo can be opened in Accepted cases."""
    reviewers = {u["id"]: u["name"] for u in db.list_users()}
    return [{"id": r["id"], "anon_id": r["anon_id"], "class_name": class_names.get(r["class_id"], "?"), "lesson": lesson_names.get(r["lesson_id"], ""),
             "date": local_time(r["captured_at"], "%d %b %Y"), "time": local_time(r["captured_at"], "%H:%M"),
             "emotion": r["emotion"], "status": r["status"], "pill": STATUS_PILLS[r["status"]],
             "reviewer": reviewers.get(r["reviewed_by"], "") if r["reviewed_by"] else "",
             "feedback_given": bool(r["feedback_given"]),
             "photo_in_accepted": r["status"] == "accepted" and bool(r["has_photo"])} for r in rows]


def class_counts(rows):
    """Head of department: per class only the numbers (captured / pending / accepted / rejected / expired)."""
    names = {c["id"]: f"{c['course_code']} · {c['course_name']}" for c in db.list_classes()}
    counts = {}
    for r in rows:
        c = counts.setdefault(r["class_id"], {"name": names.get(r["class_id"], "?"), "captured": 0,
                                              **dict.fromkeys(capture_store.STATUSES, 0)})
        c["captured"] += 1
        c[r["status"]] += 1
    return sorted(counts.values(), key=lambda c: c["name"])


def lesson_label(row):
    name = f"{row['course_code']} · {row['course_name']}" if row["course_code"] else "?"
    return f"{name} · {datetime.fromtimestamp(row['started_at']).strftime('%d %b %Y %H:%M')}"


# ---------------- photos (memory only) ----------------

def blurred(jpeg):
    """A version nobody can recognise: made very small (16 x 16) and blown up again, then blurred."""
    picture = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    size = picture.shape[0]
    tiny = cv2.resize(picture, (16, 16), interpolation=cv2.INTER_AREA)
    soft = cv2.GaussianBlur(cv2.resize(tiny, (size, size), interpolation=cv2.INTER_LINEAR), (0, 0), 6)
    return cv2.imencode(".jpg", soft, [cv2.IMWRITE_JPEG_QUALITY, 70])[1].tobytes()


def watermarked(jpeg, viewer):
    """The sharp photo with a light watermark: who is looking + when (a screenshot shows who took it)."""
    picture = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    layer = picture.copy()
    text = f"{viewer} {datetime.now():%Y-%m-%d %H:%M}"
    size = picture.shape[0]
    for row, y in enumerate(range(size // 5, size, size // 4)):
        cv2.putText(layer, text, (4 + (row % 2) * 12, y), cv2.FONT_HERSHEY_SIMPLEX, size / 560, (255, 255, 255), 1,
                    cv2.LINE_AA)
    picture = cv2.addWeighted(layer, 0.35, picture, 0.65, 0)        # light: the face stays clear
    return cv2.imencode(".jpg", picture, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()


def viewer_label():
    """The watermark text must be plain letters (OpenCV draws only A-Z): the name, else the email."""
    name = g.user["name"]
    return name if name.isascii() else g.user["email"]


def photo_response(jpeg):
    response = Response(jpeg, mimetype="image/jpeg")
    response.headers["Cache-Control"] = "no-store, max-age=0"         # never kept by the browser
    response.headers["Content-Disposition"] = "inline"                # shown, never offered as a download
    return response


# ---------------- the pages ----------------

def register(app, login_required, admin_required):
    """Adds the pages and addresses to the Flask app (called once from app.py)."""

    @app.route("/review", methods=["GET", "POST"])
    @login_required
    def review():
        check_feature()
        if request.method == "POST" or not unlocked():
            return unlock_page("review")
        touch()
        filters = {"lesson_id": request.args.get("lesson", type=int), "status": request.args.get("status") or None,
                   "emotion": request.args.get("emotion") or None}
        if filters["status"] not in (None, *capture_store.STATUSES):
            filters["status"] = None
        if filters["emotion"] not in (None, *capture_store.CRITICAL_CAPABLE):
            filters["emotion"] = None
        rows = capture_store.list_captures(teacher_id=own_scope(), **filters)
        rows = sorted(rows, key=lambda r: r["captured_at"], reverse=True)        # Part 2: newest first
        lessons = [{"id": r["lesson_id"], "label": lesson_label(r), "captures": r["captures"]}
                   for r in capture_store.lessons_with_captures(own_scope())]
        lesson_names = {l["id"]: l["label"] for l in lessons}
        class_names = {c["id"]: f"{c['course_code']} · {c['course_name']}" for c in db.list_classes()}
        cards = [dict(card(r), lesson=lesson_names.get(r["lesson_id"], ""), class_name=class_names.get(r["class_id"], ""))
                 for r in rows]
        return render_template("review.html", page="review", cards=cards, lessons=lessons,
                               yes_rates=capture_store.yes_rates(own_scope()), thresholds=capture_store.thresholds_now(),
                               filters=filters, statuses=capture_store.STATUSES,
                               emotions=capture_store.CRITICAL_CAPABLE, local=on_classroom_computer(),
                               photos=on_classroom_computer() and not db.is_admin(g.user),
                               class_counts=class_counts(rows) if db.is_admin(g.user) else None,
                               status_rows=status_rows(rows, lesson_names, class_names) if db.is_admin(g.user) else None,
                               counts=capture_store.count_by_status(teacher_id=own_scope()),
                               idle_minutes=config.CAPTURE_IDLE_MINUTES)

    @app.route("/accepted", methods=["GET", "POST"])
    @admin_required
    def accepted():
        """2026-11-24: "Accepted cases" was merged into Review captures (the head of department's status table
        shows the same accepted cases, their photo and "Feedback given") - this old address leads there."""
        check_feature()
        return redirect(url_for("review") + "#capture-status")

    def accepted_page_old():
        """The former separate Accepted cases page (kept for reference, no longer reachable)."""
        if request.method == "POST" or not unlocked():
            return unlock_page("accepted")
        touch()
        groups = {}
        for row in capture_store.list_accepted(config.RETENTION_DAYS):
            label = f"{row['course_code']} · {row['course_name']}" if row["course_code"] else "?"
            group = groups.setdefault(row["class_id"], {"label": label, "teacher": row["teacher_name"], "cards": []})
            group["cards"].append(card({**dict(row), "severity": 1, "status": "accepted"}))
        return render_template("accepted.html", page="accepted", groups=list(groups.values()),
                               local=on_classroom_computer(), idle_minutes=config.CAPTURE_IDLE_MINUTES)

    def unlock_page(target):
        """Asks for the password again. POST checks it (wrong-password limit as on the Login page)."""
        error = None
        if request.method == "POST":
            address = online.visitor_address(request)
            locked = login_limiter.seconds_locked(g.user["email"], address)
            if locked:
                error = "Too many wrong passwords. Please wait a few minutes."
            elif db.check_login(g.user["email"], request.form.get("password", "")) is None:
                login_limiter.failed(g.user["email"], address)
                error = "Wrong password. Please try again."
            else:
                login_limiter.succeeded(g.user["email"])
                session["capture_auth_at"] = session["capture_seen_at"] = time.time()
                return redirect(url_for(target))
        return render_template("capture_unlock.html", page=target, error=error, target=target)

    @app.route("/captures/<int:capture_id>/photo")
    @login_required
    def capture_photo(capture_id):
        check_feature()
        if not on_classroom_computer():
            abort(403)                         # online / phone: numbers only, never a photo
        if not unlocked():
            abort(403)
        capture = capture_store.get_capture(capture_id)
        if capture is None or not capture["has_photo"]:
            abort(404)
        if not can_see_photo(capture):
            abort(403)
        jpeg = capture_store.get_photo(capture_id)
        if jpeg is None:
            abort(404)                         # key lost: the photo cannot be read any more
        if request.args.get("show") == "1":
            capture_store.add_audit(capture_id, g.user["id"], "view", online.visitor_address(request))
            touch()
            return photo_response(watermarked(jpeg, viewer_label()))
        return photo_response(blurred(jpeg))

    @app.route("/api/captures/<int:capture_id>/review", methods=["POST"])
    @login_required
    def api_capture_review(capture_id):
        capture, error = guarded_api(capture_id)
        if error:
            return error
        answer = (request.get_json(silent=True) or {}).get("answer")
        if answer not in ("yes", "no"):
            return jsonify({"ok": False, "message": "Answer Yes or No."}), 400
        address = online.visitor_address(request)
        if answer == "yes":
            changed = capture_store.set_review(capture_id, "accepted", g.user["id"])
            if changed:
                capture_store.add_audit(capture_id, g.user["id"], "accept", address)
        else:
            changed = capture_store.set_review(capture_id, "rejected", g.user["id"])
            if changed:
                capture_store.delete_image(capture_id, "rejected")       # No: the photo is deleted at once
                capture_store.add_audit(capture_id, g.user["id"], "reject", address)
        if not changed:
            return jsonify({"ok": False, "message": "This capture was already reviewed."}), 409
        row = capture_store.get_capture(capture_id)
        # Part 2: numbers only per review (7 probabilities, emotion, Yes/No, date, class) for the Yes-rate,
        # and a "No" raises ONLY this emotion's threshold (min / max limits, logged)
        capture_store.save_review_numbers(capture_id, answer)
        if answer == "no":
            capture_store.raise_after_no(row["emotion"], g.user["id"], capture_id, address)
        # Learns from the lecturer (upgrade Step C, only when switched on): this answer may change the
        # emotion's confidence limit for the next lessons (numbers only, logged)
        capture_store.recalibrate(row["emotion"], g.user["id"], capture_id, address)
        # The class alert of that moment: "rejected" (= rejected by lecturer, not counted) or "confirmed"
        alert = None
        if row["alert_number"] is not None:
            alert = capture_store.alert_reviews(row["lesson_id"]).get(row["alert_number"])
        return jsonify({"ok": True, "status": row["status"], "alert": alert,
                        "message": "Saved. The alert was marked: rejected by lecturer." if alert == "rejected"
                        else "Saved."})

    @app.route("/api/captures/<int:capture_id>/delete", methods=["POST"])
    @login_required
    def api_capture_delete(capture_id):
        capture, error = guarded_api(capture_id)
        if error:
            return error
        if not capture["has_photo"]:
            return jsonify({"ok": False, "message": "This photo is already deleted."}), 409
        capture_store.delete_image(capture_id, "deleted_on_request")
        capture_store.add_audit(capture_id, g.user["id"], "delete_now", online.visitor_address(request))
        return jsonify({"ok": True, "status": "deleted_on_request", "message": "Photo deleted."})

    @app.route("/api/captures/<int:capture_id>/feedback", methods=["POST"])
    @admin_required
    def api_capture_feedback(capture_id):
        capture, error = guarded_api(capture_id)
        if error:
            return error
        given = bool((request.get_json(silent=True) or {}).get("given"))
        capture_store.set_feedback_given(capture_id, given)
        return jsonify({"ok": True, "given": given})
