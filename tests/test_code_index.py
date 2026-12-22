# v1.4.0: CODE_TOUR.md chapter 10 (made by tools/dashboard/make_code_index.py) must show the REAL lines, or the student opens
# the wrong place in the presentation.   Run:  python -m unittest tests.test_code_index -v

import os
import subprocess
import sys
import unittest

import config

TOOL = os.path.join(config.BASE_DIR, "tools", "dashboard", "make_code_index.py")
HAS_ALL = all(os.path.exists(os.path.join(config.BASE_DIR, *p)) for p in
              (("dataset", "README.md"), ("results", "model_v6b", "comparison.md"), ("maintenance",)))


@unittest.skipUnless(os.path.exists(TOOL) and HAS_ALL, "only in the original project")
class TestCodeIndex(unittest.TestCase):
    def test_every_line_number_is_right(self):
        answer = subprocess.run([sys.executable, TOOL, "--check"], capture_output=True, text=True)
        self.assertEqual(answer.returncode, 0, answer.stdout + answer.stderr)


if __name__ == "__main__":
    unittest.main()
