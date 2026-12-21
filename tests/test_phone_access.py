# Tests for the phone plan Step 1: open the dashboard on a phone (config.ALLOW_PHONE_ACCESS)
#  - off by default: Flask listens on 127.0.0.1 and Settings shows no phone card
#  - on: Flask listens on 0.0.0.0, Settings shows the laptop address + a QR code
#  - local network only: internet addresses are refused; login is still required from the phone
# Run from the project folder:  python -m unittest tests.test_phone_access -v

import os
import tempfile
import unittest
from unittest import mock

import config
import app as dashboard
from app import app
from core.demo import DemoEngine
from web import phone
from database import db

TEACHER = {"email": "teacher@smartclassroom.local", "password": "tpass4821", "role": "Teacher"}
PHONE = {"REMOTE_ADDR": "192.168.1.50"}          # a phone on the same Wi-Fi
HOTSPOT = {"REMOTE_ADDR": "172.20.10.3"}         # a phone that is the laptop's hotspot
INTERNET = {"REMOTE_ADDR": "8.8.8.8"}


class PhoneTestCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = (config.DATABASE_PATH, config.ALLOW_PHONE_ACCESS)
        config.DATABASE_PATH = os.path.join(self.folder.name, "test.db")
        db.init_db()
        app.config["ENGINE"] = DemoEngine(seed=0)
        app.config["TESTING"] = True

    def tearDown(self):
        config.DATABASE_PATH, config.ALLOW_PHONE_ACCESS = self.saved
        self.folder.cleanup()

    def client_from(self, environ):
        client = app.test_client()
        client.environ_base.update(environ)
        return client


class TestLocalOnly(PhoneTestCase):
    def test_off_by_default(self):
        self.assertFalse(self.saved[1])                                     # config.py: ALLOW_PHONE_ACCESS = False

    def test_local_addresses(self):
        for address in ("127.0.0.1", "192.168.1.50", "10.0.0.7", "172.20.10.3", "::1", "fe80::1"):
            self.assertTrue(phone.is_local(address), address)
        for address in ("8.8.8.8", "1.1.1.1", "", None, "not-an-ip"):
            self.assertFalse(phone.is_local(address), address)

    def test_internet_addresses_are_refused(self):
        self.assertEqual(self.client_from(INTERNET).get("/login").status_code, 403)

    def test_a_phone_must_still_sign_in(self):
        client = self.client_from(PHONE)
        self.assertEqual(client.get("/login").status_code, 200)
        self.assertIn("/login", client.get("/live").headers["Location"])     # no login -> login page
        self.assertEqual(client.get("/api/live").status_code, 401)
        client.post("/login", data=TEACHER)
        self.assertEqual(client.get("/live").status_code, 200)              # same login as on the laptop

    def test_the_hotspot_works_too(self):
        self.assertEqual(self.client_from(HOTSPOT).get("/login").status_code, 200)


class TestSettingsCard(PhoneTestCase):
    def settings_page(self):
        client = app.test_client()
        client.post("/login", data=TEACHER)
        return client.get("/settings").data.decode()

    def test_no_card_when_off(self):
        config.ALLOW_PHONE_ACCESS = False
        self.assertNotIn('id="phone"', self.settings_page())               # the desktop page stays the same

    def test_address_and_qr_code_when_on(self):
        config.ALLOW_PHONE_ACCESS = True
        with mock.patch.object(phone, "laptop_address", return_value="192.168.1.23"):
            page = self.settings_page()
        self.assertIn('id="phone"', page)
        self.assertIn("http://192.168.1.23:5000", page)
        self.assertIn("<svg", page)                                         # QR code, made in memory

    def test_no_network_message(self):
        config.ALLOW_PHONE_ACCESS = True
        with mock.patch.object(phone, "laptop_address", return_value=None):
            page = self.settings_page()
        self.assertIn("No local network found", page)


@unittest.skipUnless(os.path.exists(config.YUNET_PATH), "face_detection_yunet.onnx not downloaded (see README)")
class TestStart(PhoneTestCase):
    def start(self):
        with mock.patch("sys.argv", ["app.py"]), mock.patch.object(dashboard, "make_engine",
                                                                   return_value=DemoEngine(seed=0)), \
                mock.patch.object(dashboard, "serve") as serve:        # Waitress or Flask: never really started
            dashboard.main()
        return serve.call_args.args[1]                                 # serve(app, host, port)

    def test_listens_only_on_this_computer_when_off(self):
        config.ALLOW_PHONE_ACCESS = False
        self.assertEqual(self.start(), "127.0.0.1")

    def test_listens_on_the_local_network_when_on(self):
        config.ALLOW_PHONE_ACCESS = True
        self.assertEqual(self.start(), "0.0.0.0")


if __name__ == "__main__":
    unittest.main()
