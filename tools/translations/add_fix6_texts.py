# ============================================================
# SMART CLASSROOM - texts of the capture fixes (2026-11-24): capture panel error / limit, threshold "above",
# cooldown 30 s. Adds / updates them in translations/extra_translations.json, then run tools\build_translations.py.
# Kurdish and Malay were written by Claude: they must be CHECKED by a native speaker.
#   python tools\translations\add_fix6_texts.py
# ============================================================

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from add_part1_texts import PATH          # noqa: E402  (same file, same format)

T = [
    ("capstatus", "error_state", "Not capturing - problem", "وێنە ناگیرێت - کێشە", "Tidak menangkap - masalah"),
    ("capstatus", "limit_state", "Lesson limit reached", "سنووری وانە گەیشت", "Had pelajaran dicapai"),
    ("capstatus", "error_line", "Capture problem: {reason}", "کێشەی وێنەگرتن: {reason}", "Masalah tangkapan: {reason}"),
    ("capstatus", "loop_stopped", "the camera loop stopped", "خولی کامێرا وەستا", "gelung kamera berhenti"),
]

UPDATES = [
    ("capstatus", "reason_cooldown", "cooldown (30 s for this face)", "چاوەڕوانی (٣٠ چرکە بۆ ئەم ڕووخسارە)",
     "tempoh bertenang (30 s untuk wajah ini)"),
    ("capture", "rule_min_confidence_meaning", "The CNN must be more sure than this about the emotion.",
     "CNN دەبێت لەمە زیاتر دڵنیا بێت لە هەستەکە.", "CNN mesti lebih yakin daripada ini tentang emosi tersebut."),
]


def main():
    with open(PATH, encoding="utf-8") as f:
        rows = json.load(f)
    have = {(r["page"], r.get("key")) for r in rows}
    added = [{"page": p, "key": k, "en": en, "ckb": ckb, "ms": ms} for p, k, en, ckb, ms in T if (p, k) not in have]
    rows += added
    changed = {(p, k): {"en": en, "ckb": ckb, "ms": ms} for p, k, en, ckb, ms in UPDATES}
    for r in rows:
        if (r["page"], r.get("key")) in changed:
            r.update(changed[(r["page"], r.get("key"))])
    text = "[\n" + ",\n".join(" " + json.dumps(r, ensure_ascii=False) for r in rows) + "\n]\n"
    with open(PATH, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"added {len(added)} texts, updated {len(UPDATES)}")


if __name__ == "__main__":
    main()
