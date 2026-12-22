# Tests for the online link (Cloudflare quick tunnel - the link is new every time)
#  - start_online.bat: shows the link big, copies it to the clipboard, saves it in online_link.txt
#  - Settings & Help: the current link with a Copy button and a QR code, only while start_online.bat runs
#  - a dead link (left over, or not a Cloudflare link) is never shown
# Run from the project folder:  python -m unittest tests.test_online_link -v

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

import config
from app import app
from core.demo import DemoEngine
from tools.dashboard import start_online
from web import online
from database import db
from web.security import login_limiter

TEACHER = {"email": "teacher@smartclassroom.local", "password": "tpass4821", "role": "Teacher"}
LINK = "https://brave-lake-class-demo.trycloudflare.com"


class LinkTestCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = (config.DATABASE_PATH, config.ONLINE_MODE, online.LINK_FILE, start_online.LINK_FILE)
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        config.ONLINE_MODE = True
        online.LINK_FILE = start_online.LINK_FILE = os.path.join(self.folder.name, "online_link.txt")
        db.init_db()
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True
        login_limiter.failures.clear()
        self.client = app.test_client()
        self.client.post("/login", data=TEACHER)
        self.flag = mock.patch.dict(os.environ, {online.TUNNEL_FLAG: "1"})
        self.flag.start()

    def tearDown(self):
        self.flag.stop()
        config.DATABASE_PATH, config.ONLINE_MODE, online.LINK_FILE, start_online.LINK_FILE = self.saved
        self.folder.cleanup()

    def write_link(self, text):
        with open(online.LINK_FILE, "w", encoding="utf-8") as f:
            f.write(text)


class TestStartOnline(LinkTestCase):
    def test_link_saved_copied_and_shown_big(self):
        with mock.patch.object(start_online.subprocess, "run") as clip, mock.patch.object(start_online.os, "system"):
            output = io.StringIO()
            with redirect_stdout(output):
                start_online.show_link(LINK)
        with open(online.LINK_FILE, encoding="utf-8") as f:
            self.assertEqual(f.read(), LINK)                                   # online_link.txt
        self.assertEqual(clip.call_args.kwargs["input"], LINK.encode("ascii"))   # clipboard (clip.exe)
        self.assertIn(LINK, output.getvalue())
        self.assertIn("THE DASHBOARD IS ONLINE", output.getvalue())
        self.assertIn("copied - just press Ctrl+V", output.getvalue())

    def test_box_lines_line_up(self):
        lines = [line for line in start_online.big_box(LINK, True).splitlines() if line.startswith("#")]
        self.assertEqual(len({len(line) for line in lines}), 1)               # a straight box, no ragged edge

    def test_no_clipboard_is_not_an_error(self):
        with mock.patch.object(start_online.subprocess, "run", side_effect=OSError):
            self.assertFalse(start_online.copy_to_clipboard(LINK))


class TestSettingsCard(LinkTestCase):
    def test_link_copy_button_and_qr(self):
        self.write_link(LINK + "\n")
        page = self.client.get("/settings").data.decode()
        self.assertIn('id="online-link-card"', page)
        self.assertIn(f'translate="no">{LINK}</b>', page)
        self.assertIn('id="online-copy"', page)
        self.assertIn("<svg", page.split('id="online-qr"')[1][:300])          # QR code made in memory

    def test_waiting_until_the_tunnel_is_ready(self):
        page = self.client.get("/settings").data.decode()
        self.assertIn('id="online-link-box" hidden', page)
        self.assertEqual(self.client.get("/api/online/link").get_json()["link"], None)
        self.write_link(LINK)
        data = self.client.get("/api/online/link").get_json()
        self.assertEqual(data["link"], LINK)
        self.assertIn("<svg", data["qr"])

    def test_not_shown_when_not_started_online(self):
        self.write_link(LINK)
        with mock.patch.dict(os.environ, {online.TUNNEL_FLAG: ""}):           # e.g. start_camera.bat
            self.assertNotIn("online-link-card", self.client.get("/settings").data.decode())
        config.ONLINE_MODE = False
        self.assertIsNone(online.current_link())

    def test_only_cloudflare_links_are_shown(self):
        for text in ("https://evil.example.com", "javascript:alert(1)", LINK + "/x <script>"):
            self.write_link(text)
            self.assertIsNone(online.current_link(), text)

    def test_needs_a_login(self):
        self.write_link(LINK)
        response = app.test_client().get("/api/online/link")
        self.assertIn(response.status_code, (302, 401))
        self.assertNotIn(LINK.encode(), response.data)


if __name__ == "__main__":
    unittest.main()
