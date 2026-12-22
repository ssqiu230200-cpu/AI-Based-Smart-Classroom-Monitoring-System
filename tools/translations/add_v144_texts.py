# ============================================================
# SMART CLASSROOM - texts of v1.4.4: the Records table on a phone (swipe hint).
# Adds them to translations/extra_translations.json, then run tools\translations\build_translations.py.
# The Kurdish and Malay texts are drafts: they must be CHECKED by a native speaker.
#   python tools\translations\add_v144_texts.py
# ============================================================

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from add_part1_texts import PATH          # noqa: E402  (same file, same format)

T = [
    ("records", "swipe_hint", "Swipe the table sideways to see every column →",
     "خشتەکە بە لادا ڕابکێشە بۆ بینینی هەموو ستوونەکان ←", "Leret jadual ke tepi untuk melihat semua lajur →"),
]


def main():
    with open(PATH, encoding="utf-8") as f:
        rows = json.load(f)
    have = {(r["page"], r.get("key")) for r in rows}
    added = [{"page": p, "key": k, "en": en, "ckb": ckb, "ms": ms} for p, k, en, ckb, ms in T if (p, k) not in have]
    rows += added
    text = "[\n" + ",\n".join(" " + json.dumps(r, ensure_ascii=False) for r in rows) + "\n]\n"
    with open(PATH, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"added {len(added)} texts ({len(T) - len(added)} were already there)")


if __name__ == "__main__":
    main()
