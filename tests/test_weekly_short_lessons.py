# The weekly report must not crash when every lesson of the week is shorter than 1 minute
# (found by tools\speed\page_timing.py on 2026-11-16: /api/reports/weekly answered 500).
# Run from the project folder:  python -m unittest tests.test_weekly_short_lessons -v

import unittest

from web.reports import weighted_average


class TestWeightedAverage(unittest.TestCase):
    def test_longer_lessons_count_more(self):
        self.assertAlmostEqual(weighted_average([(80, 30), (20, 10)]), 65.0)

    def test_only_zero_minute_lessons_count_the_same(self):
        self.assertAlmostEqual(weighted_average([(80, 0), (20, 0)]), 50.0)    # before: None -> 500 error

    def test_no_lessons(self):
        self.assertIsNone(weighted_average([]))

    def test_missing_values_are_skipped(self):
        self.assertAlmostEqual(weighted_average([(None, 10), (40, 10)]), 40.0)


if __name__ == "__main__":
    unittest.main()
