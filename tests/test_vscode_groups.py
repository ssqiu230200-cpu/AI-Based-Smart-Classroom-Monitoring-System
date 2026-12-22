# v1.4.2: the VS Code grouping (explorer.fileNesting in .vscode/settings.json) folds helper files under one main
# file WITHOUT moving anything. This test checks that every group names real files in the SAME folder and that
# no file is in two groups.   Run:  python -m unittest tests.test_vscode_groups -v

import fnmatch
import json
import os
import re
import unittest

import config

SETTINGS = os.path.join(config.BASE_DIR, ".vscode", "settings.json")
FOLDERS = ("core", "web", "database", "tools", "tests")


def read_groups():
    with open(SETTINGS, encoding="utf-8") as f:
        text = re.sub(r"^\s*//.*$", "", f.read(), flags=re.M)         # the file has // comment lines
    text = re.sub(r",(\s*[}\]])", r"\1", text)                       # VS Code allows a comma before }
    return json.loads(text).get("explorer.fileNesting.patterns", {})


@unittest.skipUnless(os.path.exists(SETTINGS), "no .vscode folder in this edition")
class TestVsCodeGroups(unittest.TestCase):
    def test_groups_name_real_files_in_one_folder(self):
        groups = read_groups()
        self.assertGreaterEqual(len(groups), 20)
        for parent, children in groups.items():
            folders = [d for d in FOLDERS if os.path.exists(os.path.join(config.BASE_DIR, d, parent))]
            self.assertEqual(len(folders), 1, f"{parent} must be in exactly one folder")
            names = os.listdir(os.path.join(config.BASE_DIR, folders[0]))
            for pattern in (p.strip() for p in children.split(",")):
                self.assertTrue(fnmatch.filter(names, pattern), f"{folders[0]}/{pattern} (group {parent})")

    def test_no_file_in_two_groups(self):
        seen = {}
        for parent, children in read_groups().items():
            folder = next(d for d in FOLDERS if os.path.exists(os.path.join(config.BASE_DIR, d, parent)))
            for pattern in (p.strip() for p in children.split(",")):
                for name in fnmatch.filter(os.listdir(os.path.join(config.BASE_DIR, folder)), pattern):
                    if name == parent:
                        continue
                    self.assertNotIn((folder, name), seen, f"{folder}/{name}: {parent} and {seen.get((folder, name))}")
                    seen[(folder, name)] = parent


if __name__ == "__main__":
    unittest.main()
