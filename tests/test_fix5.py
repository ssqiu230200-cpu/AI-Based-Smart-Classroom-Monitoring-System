# Tests for the 5 fixes of 2026-11-23:
#  1. empty states: icons have a fixed small size (48 px box) - no giant lock on "Review captures"
#  2. capture photos: pending = lecturer only; accepted = lecturer + head of department (logged); rejected = nobody.
#     The head of department sees the status of every capture with class, date, time, emotion, reviewer
#  3. weekly reports: "My weekly summary" (teacher, own classes) and "Department weekly report" (head, all classes,
#     no ranking) in Records, both printable as PDF; Settings keeps only settings
# Run from the project folder:  python -m unittest tests.test_fix5 -v

import os
import re
import time
import unittest

from tests.test_capture_database import FETCH, HEAD, TEACHER
from tests.test_capture_review import OTHER, ReviewTestCase
from tests.test_teaching_assistant import ReportDatabase
from web import capture_store, db, lesson_report, weekly

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def visible(response):
    return response.data.decode().split("window.I18N")[0]


class TestEmptyStateIcons(unittest.TestCase):
    def test_icon_has_a_fixed_small_size(self):
        with open(os.path.join(ROOT, "web", "static", "css", "gold.css"), encoding="utf-8") as f:
            css = f.read()
        box = re.search(r"\.empty-state \.empty-icon \{[^}]*\}", css).group(0)
        self.assertIn("width: 48px", box)
        self.assertIn("height: 48px", box)
        self.assertRegex(css, r"\.empty-state \.empty-icon svg \{ width: 24px; height: 24px; \}")
        self.assertRegex(css, r"\.message svg[^{]*\{ width: 16px; height: 16px;")


class TestCrystalPicture(unittest.TestCase):
    def test_small_files_used_on_login_and_sidebar(self):
        folder = os.path.join(ROOT, "web", "static", "img")
        self.assertLess(os.path.getsize(os.path.join(folder, "crystal.webp")), 150 * 1024)
        self.assertLess(os.path.getsize(os.path.join(folder, "crystal_small.webp")), 20 * 1024)
        with open(os.path.join(ROOT, "web", "templates", "login.html"), encoding="utf-8") as f:
            # 2026-11-24 (student): the Login page uses the 22 Nov diamond again (tests/test_fix7.py)
            self.assertNotIn("img/crystal.webp", f.read())
        with open(os.path.join(ROOT, "web", "static", "css", "gold.css"), encoding="utf-8") as f:
            css = f.read()
        self.assertIn("prefers-reduced-motion: reduce", css)
        with open(os.path.join(ROOT, "web", "templates", "base.html"), encoding="utf-8") as f:
            self.assertIn("img/crystal_small.webp", f.read())


class TestPhotoRule(ReviewTestCase):
    def answer(self, client, capture_id, value):
        return client.post(f"/api/captures/{capture_id}/review", headers=FETCH, json={"answer": value})

    def test_pending_lecturer_only(self):
        self.assertEqual(self.client(TEACHER).get(f"/captures/{self.mine}/photo?show=1").status_code, 200)
        self.assertEqual(self.client(HEAD).get(f"/captures/{self.mine}/photo?show=1").status_code, 403)
        self.assertEqual(self.client(OTHER).get(f"/captures/{self.mine}/photo?show=1").status_code, 403)

    def test_accepted_lecturer_and_head_logged(self):
        self.answer(self.client(TEACHER), self.mine, "yes")
        head = self.client(HEAD)
        self.assertEqual(head.get(f"/captures/{self.mine}/photo?show=1").status_code, 200)
        self.assertEqual(self.client(TEACHER).get(f"/captures/{self.mine}/photo?show=1").status_code, 200)
        self.assertEqual(self.client(OTHER).get(f"/captures/{self.mine}/photo?show=1").status_code, 403)
        head_id = db.get_user_by_email(HEAD["email"])["id"]
        views = [r for r in capture_store.audit_log(self.mine) if r["action"] == "view"]
        self.assertEqual(len(views), 2)                                   # every sharp view is logged
        self.assertIn(head_id, [r["user_id"] for r in views])
        self.assertTrue(capture_store.verify_audit_log()["ok"])
        self.assertIn(f"/captures/{self.mine}/photo", visible(head.get("/review")))   # Accepted merged into Review

    def test_rejected_nobody(self):
        self.answer(self.client(TEACHER), self.mine, "no")
        for account in (TEACHER, HEAD):
            self.assertEqual(self.client(account).get(f"/captures/{self.mine}/photo?show=1").status_code, 404)
        self.assertIsNone(capture_store.get_photo(self.mine))

    def test_head_sees_status_of_every_capture(self):
        self.answer(self.client(TEACHER), self.mine, "yes")
        page = visible(self.client(HEAD).get("/review"))
        self.assertIn('id="capture-status"', page)
        for text in ("DEMO101", "IT200", "Accepted", "Pending", "Sad", "Fear", self.teacher["name"]):
            self.assertIn(text, page)
        self.assertIn(f"/captures/{self.mine}/photo", page)               # 2026-11-24: accepted -> same photo
        self.assertNotIn(f"/captures/{self.theirs}/photo", page)          # pending: lecturer only
        self.assertIn("Every time a photo is shown, it is saved in the audit log.", page)
        self.assertIn('class="empty-icon"', page)

    def test_lecturer_page_explains_the_rule(self):
        page = visible(self.client(TEACHER).get("/review"))
        self.assertIn('id="photo-rule"', page)
        self.assertNotIn('id="capture-status"', page)


class TestWeeklyReports(ReportDatabase):
    def setUp(self):
        super().setUp()
        monday = lesson_report._week_start()
        start = time.mktime(monday.timetuple()) + 9 * 3600
        self.mine = self.lesson(self.teacher["id"], self.class_a, start, sad_minutes=(3, 4), engagement=40)
        self.theirs = self.lesson(self.other["id"], self.class_b, start + 3600, engagement=80)

    def client(self, user):
        import app as dashboard
        from core.demo import DemoEngine
        dashboard.app.config["ENGINE"] = DemoEngine(seed=0)
        dashboard.app.config["TESTING"] = True
        client = dashboard.app.test_client()
        with client.session_transaction() as s:
            s["user_id"] = user["id"]
            s["last_seen"] = time.time()
        return client

    def test_my_weekly_own_classes_only(self):
        report = weekly.my_weekly(self.teacher["id"])
        self.assertEqual(report["lessons"], 1)
        self.assertEqual([c["class"] for c in report["classes"]], [lesson_report.class_text(
            lesson_report.finished_lessons(self.teacher["id"])[0])])
        self.assertEqual(len(report["weakest"]), 3)
        self.assertEqual(report["weakest"][0]["engagement"], 20)          # a sad minute: 40 - 20
        self.assertTrue(all(w["session_id"] == self.mine for w in report["weakest"]))
        self.assertEqual(report["accepted"], 0)

    def test_department_all_classes_sorted_no_ranking(self):
        report = weekly.department_weekly()
        rows = report["rows"]
        self.assertEqual(len(rows), 2)
        self.assertEqual([r["class"] for r in rows], sorted(r["class"] for r in rows))
        self.assertNotIn("teacher", rows[0])
        self.assertEqual(sum(r["negative_moments"] for r in rows), 1)     # minutes 3-4 = one moment
        self.assertEqual(set(rows[0]), {"class", "lessons", "engagement", "trend", "negative_moments", "accepted"})

    def test_pages_and_access(self):
        admin = db.get_user_by_email(db.DEFAULT_ACCOUNTS[1]["email"])
        teacher = self.client(self.teacher)
        page = visible(teacher.get("/records/my-week"))
        self.assertIn("My weekly summary", page)
        self.assertIn('id="export-pdf"', page)
        self.assertNotIn("B200", page)                                     # another teacher's class
        self.assertEqual(teacher.get("/records/department-week").status_code, 403)
        head = visible(self.client(admin).get("/records/department-week"))
        self.assertIn("Department weekly report", head)
        self.assertIn("For support, not for judging teachers.", head)
        self.assertIn("B200", head)
        self.assertIn('id="export-pdf"', head)

    def test_settings_keeps_only_settings(self):
        page = visible(self.client(self.teacher).get("/settings"))
        self.assertNotIn('id="weekly-body"', page)
        self.assertNotIn('id="week"', page)
        self.assertIn("Report a problem", page)                           # the feedback form stays


if __name__ == "__main__":
    unittest.main()
