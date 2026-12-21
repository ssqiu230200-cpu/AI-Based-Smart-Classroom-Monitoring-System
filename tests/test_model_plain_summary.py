# v1.3.1 (A4): the lower part of the AI Model page in plain words.
#   - every number on the summary cards is one of the Model Intelligence Service's own numbers (nothing new)
#   - the full Model Intelligence tabs and the four sections are behind "Show details", closed by default
# Run from the project folder:  python -m unittest tests.test_model_plain_summary -v

import json
import re
import unittest

from web import model_intelligence as mi
from web import model_page


def all_numbers(value):
    """Every number anywhere in a nested structure (as text with one decimal, like the page shows them)."""
    found = set()
    if isinstance(value, dict):
        for item in value.values():
            found |= all_numbers(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            found |= all_numbers(item)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        found.add(f"{value:g}")
    return found


class TestPlainSummary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = model_page.page_data()
        cls.intel = cls.data["intel"]
        cls.plain = cls.intel["plain"]

    def test_only_numbers_of_the_service(self):
        source = all_numbers({k: v for k, v in self.intel.items() if k != "plain"})
        # "17 results better, 3 worse": the lengths of the service's own lists (the full tab shows the same counts)
        for step in self.intel["steps"]:
            source |= {f"{len(step['improved'])}", f"{len(step['regressed'])}"}
        for number in all_numbers(self.plain):
            self.assertIn(number, source, f"{number} is not a Model Intelligence number")

    def test_best_and_weakest_really_are_the_extremes(self):
        x = self.plain.get("expressions")
        if not x:
            self.skipTest("no performance numbers")
        f1 = [c["f1"] for c in self.intel["performance"]["sets"][x["test"]]["original"]["emotions"]]
        self.assertEqual(x["best"][0]["f1"], max(f1))
        self.assertEqual(x["weak"][0]["f1"], min(f1))

    def test_empty_service_gives_no_cards(self):
        self.assertEqual(mi.plain_summary({"performance": {"status": "not_measured"}, "steps": [],
                                           "classroom": {"status": "not_measured"}}), {})


class TestPage(unittest.TestCase):
    def test_cards_and_closed_details(self):
        from tests.test_saved_login import LoginTestCase
        case = LoginTestCase()
        case.setUp()
        try:
            case.login()
            page = case.client.get("/model").data.decode()
        finally:
            case.tearDown()
        self.assertIn('id="model-plain"', page)
        self.assertEqual(len(re.findall(r'class="card kpi plain-card"', page)), 4)
        self.assertIn('<details class="card model-section intel-card" id="model-intelligence">', page)
        for details in re.findall(r"<details[^>]*>", page):
            self.assertNotIn(" open", details, details)                # every section closed by default
        self.assertGreaterEqual(page.count('class="details-toggle"'), 5)


if __name__ == "__main__":
    unittest.main()
