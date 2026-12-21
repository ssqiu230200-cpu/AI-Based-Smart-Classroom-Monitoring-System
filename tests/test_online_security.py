# Tests for the online plan Step 2: security before going online
#  - every page and data address needs a login, also through the tunnel
#  - internet visitors get Secure cookies + HSTS (https only); the laptop keeps plain http
#  - the Viewer role (e.g. the supervisor): sees the pages, every change is refused by the server
# Run from the project folder:  python -m unittest tests.test_online_security -v

import os
import tempfile
import unittest

import config
from app import app
from core.demo import DemoEngine
from database import db
from web.security import login_limiter

VIEWER = {"email": "supervisor@uni.edu", "password": "viewer-pass-1", "role": "Viewer"}
TUNNEL = {"Cf-Connecting-Ip": "62.201.244.63", "Cf-Ray": "abc-ISU", "X-Forwarded-For": "62.201.244.63",
          "X-Forwarded-Proto": "https"}
FETCH = {"X-Requested-With": "fetch"}
# /privacy: the privacy text only (the same text as on the Login page) - no data, so students may read it too
OPEN_WITHOUT_LOGIN = {"/login", "/", "/static/<path:filename>", "/privacy"}


class SecurityTestCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = (config.DATABASE_PATH, config.ONLINE_MODE)
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        config.ONLINE_MODE = True
        db.init_db()
        db.create_user("Supervisor", VIEWER["email"], VIEWER["password"], "Viewer")
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        login_limiter.failures.clear()
        self.client = app.test_client()

    def tearDown(self):
        config.DATABASE_PATH, config.ONLINE_MODE = self.saved
        self.folder.cleanup()


class TestLoginEverywhere(SecurityTestCase):
    def test_every_address_needs_a_login_through_the_tunnel(self):
        checked = 0
        for rule in app.url_map.iter_rules():
            if "GET" not in rule.methods or rule.arguments or rule.rule in OPEN_WITHOUT_LOGIN:
                continue
            status = self.client.get(rule.rule, headers=TUNNEL).status_code
            self.assertIn(status, (302, 401, 403, 404), rule.rule)            # never 200 without a login
            checked += 1
        self.assertGreaterEqual(checked, 15)


class TestSecureCookies(SecurityTestCase):
    def test_internet_visitors_get_secure_cookies(self):
        response = self.client.post("/login", data=VIEWER, headers=TUNNEL)
        cookies = response.headers.getlist("Set-Cookie")
        self.assertTrue(cookies)
        self.assertTrue(all("; Secure" in c for c in cookies), cookies)
        self.assertIn("max-age", response.headers["Strict-Transport-Security"])

    def test_the_laptop_keeps_plain_http(self):
        response = self.client.post("/login", data=VIEWER)
        self.assertTrue(all("; Secure" not in c for c in response.headers.getlist("Set-Cookie")))
        self.assertNotIn("Strict-Transport-Security", response.headers)


class TestViewer(SecurityTestCase):
    def setUp(self):
        super().setUp()
        self.client.post("/login", data=VIEWER, headers=TUNNEL)

    def test_can_look_at_the_pages(self):
        for url in ("/live", "/alerts", "/model", "/settings", "/evaluation", "/api/live", "/api/alerts"):
            self.assertEqual(self.client.get(url, headers=TUNNEL).status_code, 200, url)
        self.assertEqual(self.client.get("/manage", headers=TUNNEL).status_code, 403)

    def test_every_change_is_refused_by_the_server(self):
        for url, body in (("/api/session/start", {}), ("/api/session/stop", {}), ("/api/settings", {"threshold": 10}),
                          ("/api/coach/ask", {}), ("/api/coach/quiet", {}), ("/api/activity", {"activity": "quiz"}),
                          ("/api/labels", {"show": False}), ("/api/feedback", {"problems": ["slow"]}),
                          ("/api/evaluation/sus", {"answers": [3] * 10}), ("/api/users", {}),
                          ("/api/suggestions/feedback", {}), ("/api/camera/test", {})):
            response = self.client.post(url, json=body, headers={**FETCH, **TUNNEL})
            self.assertEqual(response.status_code, 403, url)
            self.assertIn("View only", response.get_json()["message"], url)
        self.assertFalse(app.config["ENGINE"].running)                        # nothing was started

    def test_buttons_hidden_and_forms_disabled(self):
        live = self.client.get("/live", headers=TUNNEL).data.decode()
        self.assertIn('class="viewer"', live)
        self.assertIn('id="session-btn" data-edit', live)                    # hidden by CSS for viewers
        settings = self.client.get("/settings", headers=TUNNEL).data.decode()
        self.assertIn('<fieldset class="read-only" disabled>', settings)

    def test_sees_all_classes_and_can_log_out(self):
        self.assertEqual(len(self.client.get("/api/classes", headers=TUNNEL).get_json()), len(db.list_classes()))
        self.assertEqual(self.client.post("/logout", headers=TUNNEL).status_code, 302)

    def test_head_of_department_can_add_a_viewer(self):
        admin = app.test_client()
        admin.post("/login", data={"email": "admin@smartclassroom.local", "password": "apass4821",
                                   "role": "Administrator"})
        answer = admin.post("/api/users", headers=FETCH, json={"name": "Dr Marwan", "email": "marwan@uni.edu",
                                                              "password": "strong-pass-9", "role": "Viewer"})
        self.assertTrue(answer.get_json()["ok"])
        self.assertTrue(db.is_viewer(db.get_user_by_email("marwan@uni.edu")))


if __name__ == "__main__":
    unittest.main()
