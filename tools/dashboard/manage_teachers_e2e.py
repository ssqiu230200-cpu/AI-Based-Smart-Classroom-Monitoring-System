# ============================================================
# SMART CLASSROOM - Manage teachers and classes, the whole way in real browsers (v1.4.3)
#
#   python tools\dashboard\manage_teachers_e2e.py
#
# Works on a temporary COPY of the database (placeholder names, no capture photo) - the real database, accounts
# and lessons are never changed. The real dashboard runs on port 5095 and is opened in three browsers at once:
#   - the laptop:   Google Chrome, 1440 x 900, http://127.0.0.1
#   - an iPad:      WebKit (the engine of Safari) with an iPad screen 820 x 1180 and touch, over the LAN address
#   - an iPhone:    WebKit with an iPhone screen 390 x 844 and touch, over the LAN address
#   (browser SIMULATION on this laptop: WebKit for Windows is not Safari on a real iPad / iPhone)
# Steps: sign in on the iPad with look-alike characters in the email, add a teacher, duplicate refused, add a class,
# Edit (assign an existing class, create + assign, edit, remove, save name / email), Capture allowed, delete a Viewer,
# an ended sign-in; then the NEW teacher on the laptop starts a lesson with the real camera engine (YuNet + my
# CNNs on a simulated camera with FER2013 test faces), stops it and opens the report; the existing teacher
# account (id 5 in the copy) signs in on the iPhone and sees its class, but cannot start the camera there.
# Numbers only -> results/manage_teachers_v143.json. No picture is saved.
# ============================================================

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [PROJECT, os.path.join(PROJECT, "tools", "dashboard"), os.path.join(PROJECT, "tools", "camera")]
os.chdir(PROJECT)
import two_devices_test as two                                      # noqa: E402  (sets a throwaway CAPTURE_KEY)
import config                                                       # noqa: E402

PORT = 5095
OUT = os.path.join(PROJECT, "results", "manage_teachers_v143.json")
IPAD = ("Mozilla/5.0 (iPad; CPU OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 "
        "Mobile/15E148 Safari/604.1")
PASSWORDS = {"admin": "E2e-admin-pass-1", "existing": "E2e-existing-pass-1"}
NEW_TEACHER = {"name": "E2E Teacher", "email": "e2e.teacher7@test.local", "password": "E2e-teacher-77"}
ARABIC_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def prepare_copy(folder):
    """Copy of the real database (read only), placeholder names, no photos; known passwords for 2 accounts."""
    two.copy_database(folder)
    config.ENV_PATH = os.path.join(folder, ".env")                  # never the real .env
    from database import db
    from web import passwords
    admin = next(u for u in db.list_users() if db.is_admin(u))
    existing = db.get_user(5)                                       # the teacher account made on 22 Dec (Arzhen)
    with db.connect() as c:
        for user, password in ((admin, PASSWORDS["admin"]), (existing, PASSWORDS["existing"])):
            c.execute("UPDATE users SET password_hash = ? WHERE id = ?", (passwords.hash_password(password), user["id"]))
    return admin, existing


def start_server():
    import app as dashboard
    import synthetic_classroom as sim
    import core.engine as E
    from web.history import SessionSaver
    picture = sim.graded_classroom(seed=0)[0]                      # 25 FER2013 test faces, in memory only
    E.open_camera = lambda _source: two.TimedCamera(picture)
    engine = E.CameraEngine(0)
    count = {"cnn": 0}
    real_predict = engine.classifier.predict

    def counted(*a, **k):
        count["cnn"] += 1
        return real_predict(*a, **k)
    engine.classifier.predict = counted
    engine.listener = saver = SessionSaver()
    dashboard.app.config.update(ENGINE=engine, SAVER=saver, LAN_LISTENING=True, LAN_ALLOWED=True)
    dashboard.serve(dashboard.app, "0.0.0.0", PORT, background=True)
    time.sleep(1)
    return engine, count


def sign_in(page, base, email, password):
    page.goto(base + "/login")
    page.fill("#email", email)
    page.fill("#password", password)
    try:
        with page.expect_navigation(timeout=15000):
            page.click("form:has(#password) button[type=submit]")
    except Exception:                                               # not sent (e.g. the browser refused the email)
        pass
    return "/" + page.url.split("/", 3)[-1]                       # the page only (no address in the results)


def message(page, box="#manage-message", seconds=15):
    page.wait_for_selector(f"{box}:not([hidden])", timeout=seconds * 1000)
    two.wait_until(page, f"document.querySelector('{box}').textContent.trim().length > 0", seconds)
    return page.evaluate(f"[document.querySelector('{box}').className, document.querySelector('{box}').textContent]")


def run():
    from playwright.sync_api import sync_playwright
    from database import db
    from web import phone
    result = {"date": time.strftime("%Y-%m-%d %H:%M"), "steps": {}, "browsers": {
        "laptop": "Google Chrome 1440x900 via 127.0.0.1",
        "ipad": "WebKit (Playwright, engine of Safari) 820x1180, touch, iPad user agent, via the LAN address",
        "iphone": "WebKit (Playwright) 390x844, touch, iPhone user agent, via the LAN address",
        "note": "browser simulation on the laptop - not a physical iPad / iPhone"}}
    steps = result["steps"]

    def check(name, ok, detail=""):
        steps[name] = {"ok": bool(ok), "detail": detail}
        print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""))

    folder = tempfile.mkdtemp()
    admin, existing = prepare_copy(folder)
    with db.connect() as c:
        version = c.execute("PRAGMA user_version").fetchone()[0]
    check("database copy upgraded to version 4", version == 4, f"version {version}")
    existing_classes = [c["course_code"] for c in db.list_classes(existing["id"])]
    check("existing teacher (id 5) keeps their class after the upgrade", existing_classes, ", ".join(existing_classes))
    engine, count = start_server()
    laptop, lan = f"http://127.0.0.1:{PORT}", f"http://{phone.laptop_address()}:{PORT}"
    result["lan_address_used"] = "LAN address of this laptop (same as a phone on the Wi-Fi uses)"
    with sync_playwright() as p:
        chrome, webkit = p.chromium.launch(channel="chrome", headless=True), p.webkit.launch(headless=True)

        def context(browser, base, **kw):
            c = browser.new_context(**kw)
            c.add_cookies([{"name": "cookie_notice", "value": "ok", "url": base}])
            c.on("dialog", lambda d: d.accept())                     # "Are you sure?" -> OK
            return c
        ipad_ctx = context(webkit, lan, viewport={"width": 820, "height": 1180}, is_mobile=True, has_touch=True,
                           user_agent=IPAD, device_scale_factor=2)
        ipad = ipad_ctx.new_page()

        # ---- 1. the administrator signs in on the iPad: invisible mark + full-width ＠ (as some keyboards type) ----
        typed = "\u200f" + admin["email"].replace("@", "\uff20")
        url = sign_in(ipad, lan, typed, PASSWORDS["admin"])
        check("iPad: admin signs in over LAN with look-alike characters", url.endswith("/records/department-week"), url)

        # ---- 2. add a teacher (Arabic-Indic 7 in the email), no page reload ----
        ipad.goto(lan + "/manage")
        ipad.evaluate("window.__samePage = 1")
        ipad.fill("#u-name", NEW_TEACHER["name"])
        ipad.fill("#u-email", NEW_TEACHER["email"].translate(ARABIC_DIGITS))
        ipad.fill("#u-password", NEW_TEACHER["password"])
        ipad.select_option("#u-role", "Teacher")
        ipad.tap("#user-submit")
        kind, text = message(ipad)
        new = db.get_user_by_email(NEW_TEACHER["email"])
        check("iPad: Add teacher saved in the laptop's database", "ok" in kind and new is not None, text)
        two.wait_until(ipad, f"!!document.querySelector('#c-teacher option[value=\"{new['id']}\"]')", 10)
        check("new teacher at once in Add class list and table (no reload)",
              ipad.evaluate(f"window.__samePage === 1 && !!document.querySelector('[data-edit-user=\"{new['id']}\"]')"))
        ipad.fill("#u-name", "Copy"); ipad.fill("#u-email", NEW_TEACHER["email"].upper()); ipad.fill("#u-password", "Another-pass-9")
        ipad.tap("#user-submit")
        two.wait_until(ipad, "document.querySelector('#manage-message').className.includes('error')", 10)
        check("duplicate account refused with a clear message", "already exists" in ipad.text_content("#manage-message"))

        # ---- 3. add a class for the new teacher; a second copy is refused ----
        ipad.select_option("#c-teacher", str(new["id"]))
        ipad.fill("#c-code", "E2E1"); ipad.fill("#c-name", "E2E course"); ipad.fill("#c-room", "Lab 9")
        ipad.tap("#class-submit")
        two.wait_until(ipad, "document.querySelector('#manage-message').textContent.includes('E2E1')", 10)
        e2e1 = db.find_class("E2E1")
        check("iPad: Add class for the new teacher", e2e1 is not None and [c["id"] for c in db.list_classes(new["id"])] == [e2e1["id"]])
        ipad.select_option("#c-teacher", str(new["id"]))
        ipad.fill("#c-code", "e2e1"); ipad.fill("#c-name", "again")
        ipad.tap("#class-submit")
        two.wait_until(ipad, "document.querySelector('#manage-message').textContent.includes('already exists')", 10)
        check("the same class code is not made twice", len([c for c in db.list_classes() if c["course_code"].lower() == "e2e1"]) == 1)

        # ---- 4. Edit: assign an existing class, create + assign, edit it, remove it, save name and email ----
        existing_class = next(c for c in db.list_classes() if c["course_code"] == "CS5216")
        ipad.tap(f"[data-edit-user=\"{new['id']}\"]")
        ipad.wait_for_selector("#edit-dialog[open]")
        ipad.select_option("#e-assign", str(existing_class["id"]))
        ipad.tap("#assign-btn")
        message(ipad, "#edit-message")
        two.wait_until(ipad, "document.querySelectorAll('#e-class-list li').length === 2", 10)
        ipad.fill("#n-code", "E2E2"); ipad.fill("#n-name", "Second course"); ipad.fill("#n-room", "Lab 3")
        ipad.tap("#new-class-form button[type=submit]")
        two.wait_until(ipad, "document.querySelectorAll('#e-class-list li').length === 3", 10)
        codes = sorted(c["course_code"] for c in db.list_classes(new["id"]))
        check("Edit: one teacher, several classes (existing one assigned, new one created)", codes == ["CS5216", "E2E1", "E2E2"], ", ".join(codes))
        e2e2 = db.find_class("E2E2")
        ipad.tap(f"[data-edit-class=\"{e2e2['id']}\"]")
        ipad.fill("#ce-name", "Second course (edited)")
        ipad.tap("#class-edit-form button[type=submit]")
        two.wait_until(ipad, "document.querySelector('#e-class-list').textContent.includes('(edited)')", 10)
        check("Edit: class information changed", db.get_class(e2e2["id"])["course_name"] == "Second course (edited)")
        ipad.tap(f"[data-remove-class=\"{e2e2['id']}\"]")
        two.wait_until(ipad, "document.querySelectorAll('#e-class-list li').length === 2", 10)
        check("Edit: assignment removed, the class itself kept",
              db.get_class(e2e2["id"]) is not None and "E2E2" not in [c["course_code"] for c in db.list_classes(new["id"])])
        ipad.fill("#e-name", "E2E Teacher B")
        ipad.tap("#edit-save")
        two.wait_until(ipad, "document.querySelector('#edit-message').textContent.includes('saved')", 10)
        check("Edit: name saved without making a new account", db.get_user(new["id"])["name"] == "E2E Teacher B")
        others = [c["course_code"] for c in db.list_classes() if c["id"] == existing_class["id"]]
        check("existing class now has several teachers (one class, not a copy)",
              len(others) == 1 and new["id"] in [t for c, t in db.class_teacher_links() if c == existing_class["id"]])
        ipad.tap("#edit-close")

        # ---- 5. Capture allowed for the new class (only if the head of department's main switch is on) ----
        box = f"[data-class-capture=\"{e2e1['id']}\"]"
        steps_capture_before = db.class_capture_allowed(e2e1["id"])
        if ipad.query_selector(box):
            ipad.tap(box)
            two.wait_until(ipad, f"document.querySelector('{box}').checked", 5)
            time.sleep(0.5)
            check("new class starts with Capture OFF; iPad switches Capture allowed ON",
                  not steps_capture_before and db.class_capture_allowed(e2e1["id"]))
        else:
            check("Capture main switch is off in this copy: no per-class switches shown (gate holds)", not steps_capture_before)

        # ---- 6. delete a Viewer made for the test ----
        ipad.fill("#u-name", "E2E Viewer"); ipad.fill("#u-email", "e2e.viewer@test.local"); ipad.fill("#u-password", "E2e-viewer-pass-1")
        ipad.select_option("#u-role", "Viewer")
        ipad.tap("#user-submit")
        two.wait_until(ipad, "document.querySelector('#manage-message').textContent.includes('E2E Viewer')", 10)
        viewer = db.get_user_by_email("e2e.viewer@test.local")
        ipad.wait_for_selector(f"[data-delete-user=\"{viewer['id']}\"]")
        ipad.tap(f"[data-delete-user=\"{viewer['id']}\"]")
        two.wait_until(ipad, f"!document.querySelector('[data-delete-user=\"{viewer['id']}\"]')", 10)
        check("Delete (after the confirmation): Viewer deleted, cannot sign in",
              db.is_deleted(db.get_user(viewer["id"])) and db.check_login("e2e.viewer@test.local", "E2e-viewer-pass-1") is None)
        admin_row = ipad.query_selector(f"[data-delete-user=\"{admin['id']}\"]")
        check("no Delete button for the administrator", admin_row is None)
        layout = ipad.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
        check("iPad: Manage page fits the screen (no sideways scrolling)", layout)

        # ---- 7. the new teacher on the LAPTOP: Start lesson with the real camera engine, stop, report ----
        desk = context(chrome, laptop, viewport={"width": 1440, "height": 900}).new_page()
        url = sign_in(desk, laptop, NEW_TEACHER["email"], NEW_TEACHER["password"])
        check("laptop: new teacher signs in", url.endswith("/live"), url)
        desk.click("#session-btn")
        desk.wait_for_selector("#class-dialog[open]")
        two.wait_until(desk, "document.querySelectorAll('#class-select option').length === 2", 10)
        options = desk.evaluate("[...document.querySelectorAll('#class-select option')].map(o => o.textContent)")
        check("Start lesson list = the teacher's assigned classes", len(options) == 2 and any("E2E1" in o for o in options), " | ".join(options))
        desk.select_option("#class-select", str(e2e1["id"]))
        capture_box = desk.query_selector("#class-capture")
        capture_usable = bool(capture_box) and not capture_box.is_disabled()
        if capture_usable:
            capture_box.check()
        informed = desk.evaluate("fetch('/api/students-informed').then(r => r.json()).then(a => a.informed)")
        if not informed:                                            # ethics gate: a real lesson waits for it
            desk.click("#class-start")
            time.sleep(2)
            check("Start refused until 'Students were informed' is ticked", not engine.running)
            desk.evaluate("fetch('/api/students-informed', {method: 'POST', headers: {'Content-Type': 'application/json', "
                          "'X-Requested-With': 'fetch'}, body: JSON.stringify({on: true})})")
            desk.goto(laptop + "/live")
            desk.click("#session-btn")
            desk.wait_for_selector("#class-dialog[open]")
            two.wait_until(desk, "document.querySelectorAll('#class-select option').length === 2", 10)
            desk.select_option("#class-select", str(e2e1["id"]))
            capture_box = desk.query_selector("#class-capture")
            capture_usable = bool(capture_box) and not capture_box.is_disabled()
            if capture_usable:
                capture_box.check()
        cnn_before = count["cnn"]
        desk.click("#class-start")
        two.wait_until(desk, "document.querySelector('#session-btn').textContent.toLowerCase().includes('stop')", 60)
        t0 = time.time()
        while time.time() - t0 < 25:
            time.sleep(1)
        meta = dict(engine.session_meta)
        check("lesson saved under the NEW teacher and the chosen class",
              (meta.get("teacher_id"), meta.get("class_id")) == (new["id"], e2e1["id"]))
        check("real CNN inference ran", count["cnn"] - cnn_before > 10, f"{count['cnn'] - cnn_before} CNN runs in 25 s")
        check("Capture chosen only because every gate is open", meta.get("capture_chosen") == capture_usable,
              f"capture box usable: {capture_usable}")
        desk.click("#session-btn")
        desk.wait_for_url("**/report/**", timeout=30000)
        lesson_id = int(desk.url.rstrip("/").split("/")[-1].split("?")[0])
        with db.connect() as c:
            row = c.execute("SELECT teacher_id, class_id, ended_at FROM sessions WHERE id = ?", (lesson_id,)).fetchone()
            records = c.execute("SELECT COUNT(*), MAX(total) FROM records WHERE session_id = ?", (lesson_id,)).fetchone()
        check("Stop -> report opens; lesson row has the teacher, class, end time and records",
              row and (row["teacher_id"], row["class_id"]) == (new["id"], e2e1["id"]) and row["ended_at"] and records[0] > 0,
              f"{records[0]} seconds saved, up to {records[1]} faces")
        report = desk.text_content("body")
        check("report shows the class", "E2E1" in report)

        # ---- 8. the existing teacher (id 5) on the iPhone over LAN: sign in, classes, reports - no camera ----
        phone_ctx = context(webkit, lan, viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                            user_agent=two.IPHONE, device_scale_factor=3)
        iphone = phone_ctx.new_page()
        email = existing["email"].translate(ARABIC_DIGITS)               # e.g. teacher5 typed with a Kurdish keyboard
        url = sign_in(iphone, lan, email, PASSWORDS["existing"])
        check("iPhone: existing teacher signs in over LAN", url.endswith("/live"), url)
        classes = iphone.evaluate("fetch('/api/classes').then(r => r.json()).then(list => list.map(c => c.label))")
        check("iPhone: the teacher sees their assigned class", classes == [f"{c['course_code']} · {c['course_name']}"
                                                                          for c in db.list_classes(existing["id"])], ", ".join(classes))
        refused = iphone.evaluate("fetch('/api/session/start', {method: 'POST', headers: {'Content-Type': 'application/json', "
                                  "'X-Requested-With': 'fetch'}, body: '{}'}).then(r => r.status)")
        check("iPhone: the laptop's camera cannot be started from the phone", refused == 403 and not engine.running)
        status = iphone.evaluate("fetch('/records').then(r => r.status)")
        check("iPhone: the teacher opens their records", status == 200)

        # ---- 8b. EVERY new account on the iPad / iPhone (not only one): made on the laptop or on the iPad ----
        admin_desk = context(chrome, laptop, viewport={"width": 1440, "height": 900}).new_page()
        sign_in(admin_desk, laptop, admin["email"], PASSWORDS["admin"])
        admin_desk.goto(laptop + "/manage")
        made = {"laptop teacher": ("Laptop Made", "laptop.made@test.local", "Laptop-made-pass1", "Teacher"),
                "laptop viewer": ("Laptop Viewer", "laptop.viewer@test.local", "Laptop-viewer-pass1", "Viewer")}
        for label, (name, email, password, role) in made.items():
            admin_desk.fill("#u-name", name); admin_desk.fill("#u-email", email); admin_desk.fill("#u-password", password)
            admin_desk.select_option("#u-role", role)
            admin_desk.click("#user-submit")
            two.wait_until(admin_desk, f"document.querySelector('#manage-message').textContent.includes('{name}')", 10)
        laptop_teacher = db.get_user_by_email("laptop.made@test.local")
        admin_desk.select_option("#c-teacher", str(laptop_teacher["id"]))
        admin_desk.fill("#c-code", "LAP1"); admin_desk.fill("#c-name", "Laptop course")
        admin_desk.click("#class-submit")
        two.wait_until(admin_desk, "document.querySelector('#manage-message').textContent.includes('LAP1')", 10)
        attrs = ipad.evaluate("['autocapitalize', 'autocorrect', 'spellcheck'].map(a => document.querySelector('#u-password').getAttribute(a))")
        check("iPad: first-password field has no automatic capital letter / autocorrect", attrs == ["none", "off", "false"], str(attrs))
        accounts = [("made on the laptop: Teacher", "laptop.made@test.local", "Laptop-made-pass1", "/live", "LAP1"),
                    ("made on the laptop: Viewer", "laptop.viewer@test.local", "Laptop-viewer-pass1", "/records", None),
                    ("made on the iPad: Teacher", NEW_TEACHER["email"], NEW_TEACHER["password"], "/live", "E2E1")]
        for label, email, password, home, class_code in accounts:
            for device, size, agent in (("iPad", (820, 1180), IPAD), ("iPhone", (390, 844), two.IPHONE)):
                ctx = context(webkit, lan, viewport={"width": size[0], "height": size[1]}, is_mobile=True, has_touch=True,
                              user_agent=agent)
                page = ctx.new_page()
                page.goto(lan + "/login")
                page.fill("#email", email.capitalize())                    # a capital first letter (iOS keyboard)
                page.fill("#password", password)
                page.check("input[name=remember]")
                with page.expect_navigation(timeout=15000):
                    page.tap("form:has(#password) button[type=submit]")
                path = "/" + page.url.split("/", 3)[-1]
                cookie = next((c for c in ctx.cookies() if c["name"] == config.SESSION_COOKIE_NAME), None)
                remembered = bool(cookie) and cookie.get("expires", -1) > time.time() + 3600
                ok = path.startswith(home) and remembered
                if ok and class_code:
                    labels = page.evaluate("fetch('/api/classes').then(r => r.json()).then(l => l.map(c => c.label).join(' | '))")
                    ok = class_code in labels
                check(f"{device}: {label} signs in over LAN (Remember me, own home page"
                      + (", own classes)" if class_code else ")"), ok, path)
                ctx.close()
        admin_desk.context.close()

        # ---- 9. an ended sign-in gives a sentence instead of an empty box ----
        ipad_ctx.clear_cookies()
        ipad.fill("#u-name", "Late"); ipad.fill("#u-email", "late@test.local"); ipad.fill("#u-password", "Late-pass-123"); ipad.select_option("#u-role", "Teacher")
        ipad.tap("#user-submit")
        two.wait_until(ipad, "document.querySelector('#manage-message').textContent.includes('sign')", 10)
        check("ended sign-in: clear message, nothing saved", db.get_user_by_email("late@test.local") is None,
              ipad.text_content("#manage-message"))
        chrome.close()
        webkit.close()
    if engine.running:
        engine.stop_session()
    shutil.rmtree(folder, ignore_errors=True)                       # the temporary copy (and any test capture) is gone
    result["passed"] = sum(s["ok"] for s in steps.values())
    result["total"] = len(steps)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print(f"{result['passed']} of {result['total']} steps passed -> {os.path.relpath(OUT, PROJECT)}")
    return 0 if result["passed"] == result["total"] else 1


if __name__ == "__main__":
    sys.exit(run())
