# v1.3.1 (A6): phone screens (Head of Department on an iPhone in Safari).
#   - css/phone.css changes NOTHING on a computer screen: every rule is inside @media (max-width: ...px <= 860),
#     except the one that hides the phone "Menu" button on big screens
#   - every page loads phone.css last, allows the iPhone safe areas (viewport-fit=cover) and has the Menu button
# Run from the project folder:  python -m unittest tests.test_phone_layout -v

import os
import re
import unittest

from tests.test_saved_login import LoginTestCase

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def outside_media(css):
    """The CSS that is NOT inside an @media block (comments removed)."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out, depth, i = [], 0, 0
    while i < len(css):
        if css.startswith("@media", i) and depth == 0:
            width = re.match(r"@media\s*\(max-width:\s*(\d+)px\)", css[i:])
            assert width and int(width.group(1)) <= 860, css[i:i + 60]
            j = css.index("{", i)
            depth, i = 1, j + 1
            while depth:
                depth += {"{": 1, "}": -1}.get(css[i], 0)
                i += 1
            continue
        out.append(css[i])
        i += 1
    return "".join(out).strip()


class TestPhoneCss(unittest.TestCase):
    def test_nothing_changes_on_a_computer_screen(self):
        with open(os.path.join(ROOT, "static", "css", "phone.css"), encoding="utf-8") as f:
            rest = outside_media(f.read())
        self.assertEqual(re.sub(r"\s+", " ", rest), ".menu-btn { display: none; }")


class TestPages(LoginTestCase):
    def test_login_and_dashboard_pages(self):
        login = self.client.get("/login").data.decode()
        self.login()
        page = self.client.get("/live").data.decode()
        for html in (login, page):
            self.assertIn("viewport-fit=cover", html)
            sheets = re.findall(r'/css/([a-z_]+)\.css', html.split("</head>")[0])
            self.assertIn("phone", sheets)
            self.assertLess(sheets.index("gold"), sheets.index("phone"))          # after the theme sheets
        self.assertIn('id="menu-btn"', page)
        self.assertIn('aria-controls="sidebar-nav"', page)
        self.assertIn('id="sidebar-nav"', page)


if __name__ == "__main__":
    unittest.main()
