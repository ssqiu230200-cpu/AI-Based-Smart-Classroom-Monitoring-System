# Tests for the dataset layout (2026-11-22): dataset\FER2013, dataset\FERPlus, dataset\RAF-DB, dataset\KDEF.
# No code may use the old dataset\train / dataset\test paths. No image is opened.
# Run from the project folder:  python -m unittest tests.test_dataset_layout -v

import glob
import json
import os
import sys
import re
import unittest

import config
from tests import PORTABLE_EDITION

ROOT = config.BASE_DIR
OLD_PATH = re.compile(r'dataset[/\\]+(train|test)\b|"dataset", "(train|test)"|open\("fer2013new\.csv"\)')


def code_files():
    for path in glob.glob(os.path.join(ROOT, "**", "*.py"), recursive=True):
        parts = os.path.relpath(path, ROOT).split(os.sep)
        if (parts[0] not in ("venv", "dataset") and "__pycache__" not in parts
                and os.path.basename(path) != "test_dataset_layout.py"):          # (this file checks the old paths)
            yield path


class TestDatasetLayout(unittest.TestCase):
    def test_no_code_uses_the_old_paths(self):
        bad = []
        for path in code_files():
            with open(path, encoding="utf-8", errors="ignore") as f:
                for number, line in enumerate(f, 1):
                    if OLD_PATH.search(line) and "OLD_PATH" not in line:
                        bad.append(f"{os.path.relpath(path, ROOT)}:{number}")
        self.assertEqual(bad, [])

    @unittest.skipUnless(os.path.isdir(os.path.join(ROOT, "dataset")), "no dataset folder on this computer")
    @unittest.skipIf(PORTABLE_EDITION, "the portable edition carries only the FER2013 test faces and FER+ files")
    def test_four_dataset_folders(self):
        for name in ("FER2013", "FERPlus", "RAF-DB", "KDEF"):
            self.assertTrue(os.path.isdir(os.path.join(ROOT, "dataset", name)), name)
        self.assertFalse(os.path.exists(os.path.join(ROOT, "dataset", "train")))
        self.assertFalse(os.path.exists(os.path.join(ROOT, "dataset", "test")))
        self.assertFalse(os.path.exists(os.path.join(ROOT, "fer2013new.csv")))      # moved to dataset\FERPlus
        with open(os.path.join(ROOT, "models", "labels.json")) as f:
            labels = json.load(f)
        labels = labels.get("labels", labels) if isinstance(labels, dict) else labels
        self.assertEqual(sorted(os.listdir(os.path.join(ROOT, "dataset", "FER2013", "train")))[:7], sorted(labels)[:7])

    @unittest.skipIf(PORTABLE_EDITION, "the portable edition carries only the FER2013 test faces and FER+ files")
    def test_counts_file_and_readme(self):
        path = os.path.join(ROOT, "results", "datasets.json")
        if not os.path.exists(path):
            self.skipTest("run tools\\datasets\\dataset_counts.py first")
        with open(path) as f:
            counts = json.load(f)
        self.assertEqual(list(counts), ["FER2013", "FER+", "RAF-DB", "KDEF"])
        self.assertEqual(counts["FER2013"]["total"], 35887)
        for d in counts.values():
            self.assertEqual(d["total"], sum(d["train"].values()) + sum(d["test"].values()))
        if os.path.isdir(os.path.join(ROOT, "dataset")):
            self.assertTrue(os.path.exists(os.path.join(ROOT, "dataset", "README.md")))

    def test_model_page_lists_four_datasets(self):
        from web.model_page import dataset_rows
        rows = dataset_rows()
        if rows is None:
            self.skipTest("run tools\\datasets\\dataset_counts.py first")
        self.assertEqual([r["name"] for r in rows], ["FER2013", "FER+", "RAF-DB", "KDEF"])

    def test_v6b_never_overwrites_an_old_model(self):
        sys.path.insert(0, os.path.join(ROOT, "training"))      # v1.3.0: training scripts are in the training folder
        import train_model_v6b as v6b
        base = v6b.base
        self.assertEqual(base.NEW_MODEL, "models/emotion_model_v6b_best.keras")
        for name in ("emotion_model_v3_best.keras", "emotion_model_v4b_best.keras", "emotion_model_v4c_best.keras",
                     "emotion_model_v6arch_best.keras", "emotion_model_v5_best.keras"):
            self.assertIn(name, base.PROTECTED)
        self.assertNotIn(base.NEW_MODEL, base.PROTECTED)


if __name__ == "__main__":
    unittest.main()
