# ============================================================
# SMART CLASSROOM - adds the texts of the 4-dataset table on the AI Model page
# to translations/extra_translations.json, then run tools\build_translations.py.
# Kurdish and Malay were written by Claude: they must be CHECKED by a native speaker.
#   python tools\translations\add_dataset_texts.py
# ============================================================

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from add_part1_texts import PATH          # noqa: E402  (same file, same format)

T = [
    ("model", "dataset_col", "Dataset", "داتاسێت", "Set data"),
    ("model", "train_col", "Train faces", "ڕووخساری ڕاهێنان", "Wajah latihan"),
    ("model", "test_col", "Test faces", "ڕووخساری تاقیکردنەوە", "Wajah ujian"),
    ("model", "total_col", "Total", "کۆی گشتی", "Jumlah"),
    ("model", "used_by_col", "Used by", "بەکارهاتووە لە", "Digunakan oleh"),
    ("model", "datasets_note",
     "FER+ = the same FER2013 pictures with labels from 10 people. KDEF test = 14 people never used for training. "
     "Research use only: no dataset picture is shown or shared.",
     "FER+ = هەمان وێنەکانی FER2013 بە لەیبڵی ١٠ کەس. تاقیکردنەوەی KDEF = ١٤ کەس کە هەرگیز بۆ ڕاهێنان بەکارنەهاتوون. "
     "تەنها بۆ توێژینەوە: هیچ وێنەیەکی داتاسێت پیشان نادرێت و هاوبەش ناکرێت.",
     "FER+ = gambar FER2013 yang sama dengan label daripada 10 orang. Ujian KDEF = 14 orang yang tidak pernah "
     "digunakan untuk latihan. Untuk penyelidikan sahaja: tiada gambar set data ditunjuk atau dikongsi."),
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
