# Every page in the sidebar (v1.3.1: and the pages opened from them), for every role (Teacher, Head of Department = Administrator, Viewer):
#   1. server side (always): no page answers with a 500 error
#   2. in a real browser (headless Microsoft Edge, skipped when Edge is not installed): no JavaScript error, no
#      failed promise, no console.error, and no request of the page (fetch / XHR / images) answers 500 or more
# The dashboard runs on a temporary database with the simulated classroom (nothing real is opened or saved).
# Run from the project folder:  python -m unittest tests.test_every_page_every_role -v

import json
import os
import re
import socket
import sys
import tempfile
import time
import unittest

import config
import app as app_module
from app import app
from core.demo import DemoEngine
from database import db

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools", "evaluation"))
VIEWER = {"email": "viewer.test@smartclassroom.local", "password": "viewer-test-pass-7"}

# Recorded inside every page before its own scripts run (Page.addScriptToEvaluateOnNewDocument)
RECORD_ERRORS = """
window.__errs = [];
window.addEventListener('error', e => window.__errs.push('error: ' + (e.message || (e.target && (e.target.src || e.target.href)) || 'load failed')), true);
window.addEventListener('unhandledrejection', e => window.__errs.push('promise: ' + (e.reason && e.reason.message || e.reason)));
(() => { const log = console.error; console.error = function (...a) { window.__errs.push('console: ' + a.join(' ')); return log.apply(this, a); }; })();
(() => { const f = window.fetch; window.fetch = async function (...a) { const r = await f.apply(this, a);
  if (r.status >= 500) window.__errs.push('fetch ' + r.status + ': ' + (a[0] && a[0].url || a[0])); return r; }; })();
"""


def accounts():
    teacher, admin = (next(a for a in db.DEFAULT_ACCOUNTS if a["role"] == role) for role in ("Teacher", "Administrator"))
    return [("Teacher", teacher["email"], db.first_run_password(teacher)),
            ("Head of Department", admin["email"], db.first_run_password(admin)),
            ("Viewer", VIEWER["email"], VIEWER["password"])]


def sidebar_links(html):
    nav = re.search(r'<nav class="nav"[^>]*>(.*?)</nav>', html, re.S)
    return [h for h in re.findall(r'href="(/[^"#?]*)"', nav.group(1) if nav else "") if h != "/logout"]


class PagesTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(cls.folder.name, "pages.db")
        db.init_db()
        db.create_user("Viewer Test", VIEWER["email"], VIEWER["password"], "Viewer")
        # one finished lesson of the teacher, so the lesson report page can be opened too
        teacher = next(u for u in db.list_users() if u["role"] == "Teacher")
        cls.lesson = db.start_session(time.time() - 600, "Test class", False, teacher_id=teacher["id"])
        db.end_session(cls.lesson, time.time() - 60)
        app.config.update(ENGINE=DemoEngine(seed=0), TESTING=True)

    @classmethod
    def extra_pages(cls, role):
        """v1.3.1: pages that are not in the sidebar but opened from other pages (also checked)."""
        pages = {"Teacher": ["/setup#camera", f"/report/{cls.lesson}"],
                 "Head of Department": ["/setup#camera", f"/report/{cls.lesson}", "/records/department-week",
                                        "/hod/live", f"/hod/live?session={cls.lesson}",
                                        "/live?mode=watch", "/live?mode=camera"],
                 "Viewer": [f"/report/{cls.lesson}"]}
        return pages[role]

    @classmethod
    def tearDownClass(cls):
        config.DATABASE_PATH = cls.saved
        cls.folder.cleanup()


class TestNoServerError(PagesTestCase):
    def test_every_sidebar_page_for_every_role(self):
        for role, email, password in accounts():
            client = app.test_client()
            client.post("/login", data={"email": email, "password": password})
            links = sidebar_links(client.get("/records").data.decode())
            self.assertGreater(len(links), 2, role)
            for link in links + self.extra_pages(role):
                with self.subTest(role=role, page=link):
                    self.assertLess(client.get(link).status_code, 500, f"{role} {link}")


def edge_path():
    try:
        import chapter4_screenshots as c4
    except Exception:                                  # noqa: BLE001
        return None
    return c4.EDGE if os.path.exists(c4.EDGE) else None


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@unittest.skipUnless(edge_path(), "Microsoft Edge not found: browser part skipped")
class TestNoJavaScriptError(PagesTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.port = free_port()
        app.config["TESTING"] = False
        app_module.serve(app, "127.0.0.1", cls.port, background=True)
        for _ in range(60):
            try:
                with socket.create_connection(("127.0.0.1", cls.port), timeout=1):
                    break
            except OSError:
                time.sleep(0.5)

    @classmethod
    def tearDownClass(cls):
        app.config["TESTING"] = True
        super().tearDownClass()

    def browser(self):
        import chapter4_screenshots as c4
        c4.DEBUG_PORT = free_port()
        browser = c4.Browser()
        browser.tab.call("Page.addScriptToEvaluateOnNewDocument", source=RECORD_ERRORS)
        return browser

    def test_no_javascript_error_on_any_sidebar_page(self):
        base = f"http://127.0.0.1:{self.port}"
        problems, checked = [], []
        for role, email, password in accounts():
            browser = self.browser()
            try:
                browser.open(base + "/login", wait=2)
                browser.tab.js("""(() => { const f = document.querySelector('[name=email]').form;
                    f.querySelector('[name=email]').value = %s; f.querySelector('[name=password]').value = %s;
                    f.submit(); })()""" % (json.dumps(email), json.dumps(password)))
                time.sleep(3)
                links = browser.tab.js("[...document.querySelectorAll('nav.nav a')].map(a => a.getAttribute('href'))"
                                       ".filter(h => h && h.startsWith('/') && h !== '/logout')") or []
                self.assertGreater(len(links), 2, f"{role}: sidebar not found after login")
                links += self.extra_pages(role)
                checked.append((role, len(links)))
                for link in links:
                    browser.open(base + link, wait=5 if link == "/live" else 3)
                    status = browser.tab.js("(performance.getEntriesByType('navigation')[0] || {}).responseStatus || 0")
                    self.assertTrue(browser.tab.js("Array.isArray(window.__errs)"), f"{role} {link}: recorder missing")
                    errors = browser.tab.js("window.__errs") or []
                    if status >= 500 or errors:
                        problems.append(f"{role} {link}: status {status} {errors[:3]}")
            finally:
                browser.close()
        self.assertEqual(problems, [])
        print("\n   pages checked per role:", checked)


if __name__ == "__main__":
    unittest.main()
