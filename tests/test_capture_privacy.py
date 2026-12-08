# Tests for Step 7 of "Critical emotion capture": security and privacy.
#  - feature off: every old privacy text exactly as before ("no images stored" ...)
#  - feature on: the new privacy text on Login, Settings privacy, student notice and Evaluation & Ethics
#    in all three languages, and no page still says that no images are stored
#  - photos never in an export (CSV, PDF/print pages, JSON) and never online
#  - only web/capture_store.py touches the photo table; the training scripts never read the database
# Run from the project folder:  python -m unittest tests.test_capture_privacy -v

import glob
import os
import re
import unittest
from unittest import mock

import config
from app import app
from core.demo import DemoEngine
from tests.test_capture_database import HEAD, TEACHER, DatabaseTestCase
from tests.test_capture_review import JPEG
from web import capture_store
from web.security import login_limiter

NEW_TEXT = {
    "en": "Only short face photos of critical moments are kept, encrypted, for lecturer review, and deleted after "
          "7 days at the latest. Rejected photos are deleted at once. The system never recognises who a student is.",
    "ckb": "تەنها وێنەی کورتی ڕووخسار لە ساتە گرنگەکاندا، بە نهێنیکراوی، بۆ پێداچوونەوەی مامۆستا هەڵدەگیرێت، و لە ماوەی "
           "7 ڕۆژدا دەسڕدرێتەوە. وێنە ڕەتکراوەکان یەکسەر دەسڕدرێنەوە. سیستەمەکە هەرگیز ناناسێتەوە قوتابی کێیە.",
    "ms": "Hanya foto wajah ringkas bagi saat kritikal disimpan, disulitkan, untuk semakan pensyarah, dan dipadam "
          "selewat-lewatnya selepas 7 hari. Foto yang ditolak dipadam serta-merta. Sistem tidak pernah mengenal pasti siapa pelajar.",
}
# Old sentences that would not be true while photos are kept
OLD_CLAIMS = ["Privacy by design: no images, video or biometric data stored", "Face images and video are never stored",
              "Processed in memory · no images stored", "Nothing is recorded", "No images or videos are saved",
              "no names or photos are kept", "Only numbers are saved · no images or names",
              "Only numbers are saved · no names of students, no images", "0 images"]
PAGES = ["/login", "/live", "/alerts", "/settings", "/evaluation", "/evaluation/notice"]


def visible(html):
    """The page without the language texts given to JavaScript (window.I18N holds every text)."""
    return html.split("window.I18N")[0]


class PrivacyTestCase(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        login_limiter.failures.clear()

    def client(self, account=TEACHER, lang="en"):
        client = app.test_client()
        client.set_cookie("lang", lang)
        client.post("/login", data=account)
        return client

    def pages(self, lang="en"):
        signed_in = self.client(lang=lang)
        anonymous = app.test_client()
        anonymous.set_cookie("lang", lang)
        return {page: visible((anonymous if page == "/login" else signed_in).get(page).data.decode()) for page in PAGES}


class TestFeatureOff(PrivacyTestCase):
    def test_old_privacy_texts_unchanged(self):
        pages = self.pages()
        # Login: since the privacy update both modes are always explained (tests/test_privacy_modes.py)
        self.assertIn("No images stored by default — only numbers", pages["/login"])
        self.assertIn("No images", pages["/login"])
        self.assertIn("Face images and video are never stored", pages["/settings"])
        self.assertIn("Processed in memory · no images stored", pages["/live"])
        self.assertIn("Nothing is recorded", pages["/evaluation/notice"])
        for html in pages.values():
            self.assertNotIn(NEW_TEXT["en"], html)


@mock.patch.object(config, "CAPTURE_CRITICAL", True)
class TestFeatureOn(PrivacyTestCase):
    def test_new_text_in_three_languages(self):
        for lang, text in NEW_TEXT.items():
            pages = self.pages(lang)
            # Login and Evaluation now show the two-mode texts instead (tests/test_privacy_modes.py).
            # Settings (fix step 2): the long switch was removed - the Privacy card has the short line instead
            # (tests/test_settings_tabs.py); the student notice keeps the full sentence.
            self.assertIn(text, pages["/evaluation/notice"], lang)
            self.assertNotIn(text, pages["/settings"].split("window.I18N")[0], lang)
            self.assertIn('dir="rtl"' if lang == "ckb" else 'dir="ltr"', pages["/login"])     # Kurdish right-to-left

    def test_no_page_says_no_images_are_stored(self):
        for page, html in self.pages().items():
            for claim in OLD_CLAIMS:
                self.assertNotIn(claim, html, f"{page}: {claim}")
        self.assertIn("by default · optional review photos encrypted, max 7 days", self.pages()["/login"])


@mock.patch.object(config, "CAPTURE_CRITICAL", True)
class TestNoPhotosInExports(PrivacyTestCase):
    EXPORTS = ["/reports/weekly.csv", "/reports/weekly/print", "/api/reports/weekly", "/api/live", "/api/alerts",
               "/api/evaluation", "/evaluation/real_class.csv", "/evaluation/sus.csv", "/evaluation/sus/print",
               "/evaluation", "/alerts", "/settings"]

    def test_no_photo_bytes_anywhere(self):
        capture_id = capture_store.add_capture(self.lesson, 1, self.teacher["id"], "S03", "sad", 0.8, 2, JPEG, 7)
        capture_store.set_review(capture_id, "accepted", self.teacher["id"])
        stored = self.raw("SELECT image_enc FROM critical_captures")[0]["image_enc"]
        for account in (TEACHER, HEAD):
            client = self.client(account)
            for url in self.EXPORTS:
                answer = client.get(url)
                self.assertIn(answer.status_code, (200, 302), url)
                body = answer.data
                self.assertNotIn(b"\xff\xd8\xff", body, url)              # no JPEG
                self.assertNotIn(stored[:40], body, url)                 # no encrypted photo
                self.assertNotIn(b"/captures/", body, url)               # not even a link to a photo

    def test_photo_never_online(self):
        capture_id = capture_store.add_capture(self.lesson, 1, self.teacher["id"], "S03", "sad", 0.8, 2, JPEG, 7)
        client = self.client()
        client.post("/review", data={"password": TEACHER["password"]})
        with mock.patch.object(config, "ONLINE_MODE", True):
            for show in ("", "?show=1"):
                self.assertEqual(client.get(f"/captures/{capture_id}/photo{show}", headers={"Cf-Ray": "x"}).status_code, 403)
            page = client.get("/review", headers={"Cf-Ray": "x"}).data.decode()
        self.assertIn("Photos can only be reviewed on the classroom computer.", page)
        self.assertNotIn("/captures/", page)


class TestCodeRules(unittest.TestCase):
    def python_files(self):
        for path in glob.glob(os.path.join(config.BASE_DIR, "**", "*.py"), recursive=True):
            relative = os.path.relpath(path, config.BASE_DIR)
            if relative.split(os.sep)[0] not in ("venv", "dataset", "tests", "_portable"):   # _portable: old copies
                with open(path, encoding="utf-8", errors="ignore") as f:
                    yield relative, f.read()

    def test_only_the_capture_service_touches_the_photo_table(self):
        """SQL that writes the capture table or reads a photo exists in web/capture_store.py only."""
        sql = re.compile(r"(INSERT INTO|UPDATE|DELETE FROM)\s+critical_captures|SELECT[^\"']*\bimage_enc\b")
        users = sorted(name for name, source in self.python_files() if sql.search(source))
        self.assertEqual(users, [os.path.join("web", "capture_store.py")])

    def test_training_scripts_never_read_the_database(self):
        for name, source in self.python_files():
            if "train" in os.path.basename(name) or os.path.basename(name).startswith("evaluate"):
                for word in ("sqlite3", "smart_classroom.db", "capture_store", "critical_captures"):
                    self.assertNotIn(word, source, f"{name}: {word}")


if __name__ == "__main__":
    unittest.main()
