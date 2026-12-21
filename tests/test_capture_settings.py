# Tests for Step 1 of "Critical emotion capture": the settings and the emotion priority.
#  - feature OFF (default): the dashboard looks exactly as before (no card, no new texts)
#  - normal emotions (happy, surprise, neutral) can NEVER be critical, whatever the settings
#  - feature ON: the card on Settings & Help; the head of department can change it, teachers only see it
#  - without the cryptography package the feature stays off and the card says why
# Run from the project folder:  python -m unittest tests.test_capture_settings -v

import json
import os
import tempfile
import unittest
from unittest import mock

import config
from app import app
from core import capture_rules
from core.demo import DemoEngine
from database import db
from web.security import login_limiter

TEACHER = {"email": "teacher@smartclassroom.local", "password": "tpass4821", "role": "Teacher"}
HEAD = {"email": "admin@smartclassroom.local", "password": "apass4821", "role": "Administrator"}
VIEWER = {"email": "supervisor@uni.edu", "password": "viewer-pass-1", "role": "Viewer"}
FETCH = {"X-Requested-With": "fetch"}
GOOD = {"min_seconds": 15, "min_confidence": 0.7, "once_per_emotion": True, "max_per_lesson": 50,
        "size_px": 224, "jpeg_quality": 80, "min_face_px": 60, "retention_days": 5}


class CaptureTestCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = config.DATABASE_PATH
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()
        db.create_user("Supervisor", VIEWER["email"], VIEWER["password"], "Viewer")
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        login_limiter.failures.clear()

    def tearDown(self):
        config.DATABASE_PATH = self.saved
        self.folder.cleanup()

    @staticmethod
    def client(account):
        client = app.test_client()
        client.post("/login", data=account)
        return client


class TestFeatureOff(CaptureTestCase):
    def test_off_by_default(self):
        self.assertFalse(config.CAPTURE_CRITICAL)
        self.assertFalse(capture_rules.is_enabled())

    def test_pages_look_as_before(self):
        for account in (TEACHER, VIEWER):                         # teachers and the viewer see nothing new
            settings = self.client(account).get("/settings").data.decode()
            self.assertNotIn('id="capture-card"', settings)
            self.assertNotIn("Critical emotion capture", settings.split("window.I18N")[0])
            self.assertIn("Face images and video are never stored", settings)    # old privacy text unchanged
        head = self.client(HEAD)
        self.assertNotIn('id="capture-priority"', head.get("/model").data.decode())

    def test_head_of_department_sees_only_the_switch(self):
        """Off: the head of department's card has only the on/off switch (no settings, no photos)."""
        settings = self.client(HEAD).get("/settings").data.decode()
        self.assertIn('id="capture-switch"', settings)
        self.assertNotIn('id="capture-switch" checked', settings)
        self.assertNotIn('id="capture-fields"', settings)
        self.assertIn("Face images and video are never stored", settings)


class TestSwitch(CaptureTestCase):
    def test_head_of_department_switches_it_on_and_off(self):
        with mock.patch.object(config, "CAPTURE_CRITICAL", False):          # restored after the test
            head = self.client(HEAD)
            answer = head.post("/api/capture/switch", headers=FETCH, json={"on": True}).get_json()
            self.assertEqual(answer["message"], "Critical emotion capture is on.")
            self.assertTrue(config.CAPTURE_CRITICAL)
            self.assertTrue(db.get_capture_switch())
            self.assertIn('id="capture-switch" checked', head.get("/settings").data.decode())
            head.post("/api/capture/switch", headers=FETCH, json={"on": False})
            self.assertFalse(config.CAPTURE_CRITICAL)
            self.assertFalse(db.get_capture_switch())

    def test_only_the_head_of_department(self):
        with mock.patch.object(config, "CAPTURE_CRITICAL", False):
            for account in (TEACHER, VIEWER):
                answer = self.client(account).post("/api/capture/switch", headers=FETCH, json={"on": True})
                self.assertEqual(answer.status_code, 403, account["role"])
            self.assertFalse(config.CAPTURE_CRITICAL)
            self.assertIsNone(db.get_capture_switch())

    def test_saved_switch_wins_at_start(self):
        from app import apply_capture_switch
        with mock.patch.object(config, "CAPTURE_CRITICAL", False):
            apply_capture_switch()                                        # never used: config stays
            self.assertFalse(config.CAPTURE_CRITICAL)
            db.save_capture_switch(True)
            apply_capture_switch()
            self.assertTrue(config.CAPTURE_CRITICAL)

    def test_save_address_does_not_exist(self):
        self.assertEqual(self.client(HEAD).post("/api/capture/settings", headers=FETCH, json=GOOD).status_code, 404)


class TestPriority(unittest.TestCase):
    def test_default_priority(self):
        levels = capture_rules.priority()
        self.assertEqual(sorted(e for e, level in levels.items() if level == "critical"),
                         ["angry", "disgust", "fear", "sad"])
        self.assertEqual(sorted(e for e, level in levels.items() if level == "normal"), ["happy", "neutral", "surprise"])

    def test_normal_emotions_are_never_critical(self):
        everything_critical = {e: "critical" for e in config.EMOTION_PRIORITY}
        with mock.patch.object(config, "EMOTION_PRIORITY", everything_critical):
            for emotion in ("happy", "surprise", "neutral"):
                self.assertFalse(capture_rules.is_critical(emotion), emotion)
                self.assertFalse(capture_rules.is_critical(emotion, saved={emotion: "critical"}), emotion)
            self.assertTrue(capture_rules.is_critical("sad"))

    def test_saved_priority_can_make_a_critical_emotion_normal(self):
        self.assertFalse(capture_rules.is_critical("disgust", saved={"disgust": "normal"}))
        self.assertTrue(capture_rules.is_critical("sad", saved={"sad": "nonsense"}))     # a bad value is ignored


class TestCheckSettings(unittest.TestCase):
    def test_good_values(self):
        settings, error = capture_rules.check_capture_settings(GOOD)
        self.assertIsNone(error)
        self.assertEqual(settings, GOOD)

    def test_values_outside_the_range_are_refused(self):
        for name, value in (("retention_days", 8), ("min_confidence", 0.3), ("max_per_lesson", 101),
                            ("min_face_px", 10), ("min_seconds", "ten")):
            settings, error = capture_rules.check_capture_settings({**GOOD, name: value})
            self.assertIsNone(settings, name)
            self.assertEqual(error, "Some capture settings are outside the allowed range.")
        self.assertIsNone(capture_rules.check_capture_settings({"min_seconds": 10})[0])     # missing values

    def test_defaults_come_from_config(self):
        self.assertEqual(capture_rules.DEFAULT_CAPTURE_SETTINGS,
                         {"min_seconds": 10, "min_confidence": 0.55, "once_per_emotion": True, "max_per_lesson": 30,
                          "size_px": 224, "jpeg_quality": 80, "min_face_px": 60, "retention_days": 7})
        self.assertIsNone(capture_rules.check_capture_settings(capture_rules.DEFAULT_CAPTURE_SETTINGS)[1])


@mock.patch.object(config, "CAPTURE_CRITICAL", True)
@mock.patch.object(capture_rules, "missing_package", lambda: None)       # as if cryptography is installed
class TestFeatureOn(CaptureTestCase):
    def test_head_of_department_can_change_the_settings(self):
        head = self.client(HEAD)
        page = head.get("/settings").data.decode()
        self.assertIn('id="capture-card"', page)
        self.assertIn('id="capture-save"', page)
        answer = head.post("/api/capture/settings", headers=FETCH, json=GOOD)
        self.assertEqual(answer.get_json()["message"], "Capture settings saved.")
        self.assertEqual(db.get_capture_settings(), GOOD)
        page = head.get("/settings").data.decode()
        self.assertRegex(page, r'id="capture-retention_days" data-capture="retention_days" data-scale="1"\s+value="5"')
        self.assertRegex(page, r'id="capture-min_confidence" data-capture="min_confidence" data-scale="100"\s+value="70.0"')

    def test_teachers_and_viewers_see_only_the_header_and_security(self):
        """Short card: teachers / viewer get the header (no switch) and the Security checklist, read-only."""
        for account in (TEACHER, VIEWER):
            client = self.client(account)
            page = client.get("/settings").data.decode()
            self.assertIn('id="capture-card"', page, account["role"])
            for hidden in ('id="capture-switch"', 'id="capture-fields"', 'id="capture-save"', 'id="capture-audit-check"'):
                self.assertNotIn(hidden, page, f"{account['role']}: {hidden}")
            self.assertIn("Encrypted in the database", page.split("window.I18N")[0])      # Security section
            self.assertIn("Only the head of department can change these settings.", page)
            self.assertEqual(client.post("/api/capture/settings", headers=FETCH, json=GOOD).status_code, 403)
        self.assertEqual(db.get_capture_settings(), capture_rules.DEFAULT_CAPTURE_SETTINGS)

    def test_bad_values_are_not_saved(self):
        answer = self.client(HEAD).post("/api/capture/settings", headers=FETCH, json={**GOOD, "retention_days": 30})
        self.assertEqual(answer.status_code, 400)
        self.assertEqual(db.get_capture_settings()["retention_days"], 7)

    def test_teacher_settings_are_not_changed(self):
        before = db.get_settings()
        self.client(HEAD).post("/api/capture/settings", headers=FETCH, json=GOOD)
        self.assertEqual(db.get_settings(), before)
        self.assertNotIn("capture", db.get_settings())

    def test_priority_on_the_ai_model_page(self):
        page = self.client(TEACHER).get("/model").data.decode()
        self.assertIn('id="capture-priority"', page)
        self.assertIn("Sad → Critical", page)
        self.assertIn("Happy → Normal", page)

    def test_enabled_only_with_encryption(self):
        self.assertTrue(capture_rules.is_enabled())
        self.assertIsNone(capture_rules.off_reason())


@mock.patch.object(config, "CAPTURE_CRITICAL", True)
@mock.patch.object(capture_rules, "missing_package", lambda: "cryptography")
class TestMissingEncryption(CaptureTestCase):
    def test_stays_off_and_says_why(self):
        self.assertFalse(capture_rules.is_enabled())
        self.assertEqual(capture_rules.off_reason(), "missing_cryptography")
        page = self.client(HEAD).get("/settings").data.decode()
        self.assertIn("pip install cryptography", page)


class TestThreeLanguages(unittest.TestCase):
    def test_new_texts_in_every_language(self):
        folder = os.path.join(config.BASE_DIR, "translations")
        texts = {}
        for lang in ("en", "ckb", "ms"):
            with open(os.path.join(folder, f"{lang}.json"), encoding="utf-8") as f:
                texts[lang] = json.load(f)
        keys = [k for k in texts["en"] if k.startswith("capture.")] + ["messages.capture_settings_saved"]
        self.assertGreaterEqual(len(keys), 18)
        for key in keys:
            for lang in ("ckb", "ms"):
                self.assertIn(key, texts[lang], f"{lang}: {key}")
                self.assertNotEqual(texts[lang][key], texts["en"][key], f"{lang}: {key}")
        self.assertEqual(texts["ckb"]["capture.critical_emotion_capture"], "وێنەگرتنی هەستی گرنگ")
        self.assertEqual(texts["ms"]["capture.critical_emotion_capture"], "Tangkapan emosi kritikal")


if __name__ == "__main__":
    unittest.main()
