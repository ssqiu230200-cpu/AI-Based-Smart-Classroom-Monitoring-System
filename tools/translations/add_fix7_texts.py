# ============================================================
# SMART CLASSROOM - texts of the "Setup" tab (2026-11-24): AI Model + Camera in one tab, the 4 status essentials.
# Adds them to translations/extra_translations.json, then run tools\build_translations.py.
# Kurdish and Malay were written by Claude: they must be CHECKED by a native speaker.
#   python tools\translations\add_fix7_texts.py
# ============================================================

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from add_part1_texts import PATH          # noqa: E402  (same file, same format)

T = [
    ("setuptab", "nav", "Setup", "ڕێکخستن", "Persediaan"),
    ("setuptab", "title", "SETUP", "ڕێکخستن", "PERSEDIAAN"),
    ("setuptab", "subtitle", "AI model and camera in one place · numbers only, never a picture",
     "مۆدێلی AI و کامێرا لە یەک شوێن · تەنها ژمارە، هەرگیز وێنە نا",
     "Model AI dan kamera di satu tempat · nombor sahaja, tiada gambar"),
    ("setuptab", "status_title", "Status", "دۆخ", "Status"),
    ("setuptab", "camera_connected", "Camera connected", "کامێرا پەیوەستە", "Kamera disambung"),
    ("setuptab", "model_running", "AI model running", "مۆدێلی AI کاردەکات", "Model AI berjalan"),
    ("setuptab", "database_connected", "Database connected", "بنکەدراوە پەیوەستە", "Pangkalan data disambung"),
    ("setuptab", "last_capture", "Last capture", "دوایین وێنەگرتن", "Tangkapan terakhir"),
    ("setuptab", "yes", "Yes", "بەڵێ", "Ya"),
    ("setuptab", "no", "No", "نەخێر", "Tidak"),
    ("setuptab", "yes_running", "Yes (lesson running)", "بەڵێ (وانە بەردەوامە)", "Ya (pelajaran berjalan)"),
    ("setuptab", "loaded", "Ready (no lesson now)", "ئامادەیە (ئێستا وانە نییە)", "Sedia (tiada pelajaran sekarang)"),
    ("setuptab", "not_in_use", "Not in use (no lesson now)", "بەکارنایەت (ئێستا وانە نییە)",
     "Tidak digunakan (tiada pelajaran sekarang)"),
    ("setuptab", "none_yet", "None yet", "هێشتا نییە", "Belum ada"),
    ("setuptab", "tab_model", "AI Model", "مۆدێلی AI", "Model AI"),
    ("setuptab", "tab_camera", "Camera", "کامێرا", "Kamera"),
    ("setuptab", "model_name", "Model", "مۆدێل", "Model"),
    ("setuptab", "status", "Status", "دۆخ", "Status"),
    ("setuptab", "status_running", "Loaded and running (lesson)", "بارکراوە و کاردەکات (وانە)", "Dimuatkan dan berjalan (pelajaran)"),
    ("setuptab", "status_loaded", "Loaded (ready)", "بارکراوە (ئامادە)", "Dimuatkan (sedia)"),
    ("setuptab", "status_off", "Not loaded", "بارنەکراوە", "Tidak dimuatkan"),
    ("setuptab", "threshold", "Capture confidence threshold", "سنووری دڵنیایی وێنەگرتن", "Ambang keyakinan tangkapan"),
    ("setuptab", "threshold_note", "a capture needs a confidence above this", "وێنەگرتن پێویستی بە دڵنیایی زیاتر لەمە هەیە",
     "tangkapan memerlukan keyakinan melebihi nilai ini"),
    ("setuptab", "interval", "Capture interval", "ماوەی نێوان وێنەگرتنەکان", "Selang tangkapan"),
    ("setuptab", "interval_value", "{n} s per face", "{n} چرکە بۆ هەر ڕووخسارێک", "{n} s setiap wajah"),
    ("setuptab", "accuracy", "Accuracy (test faces)", "وردی (ڕووخساری تاقیکردنەوە)", "Ketepatan (wajah ujian)"),
    ("setuptab", "accuracy_value", "FER+ {f}% · RAF-DB {r}%", "FER+ {f}% · RAF-DB {r}%", "FER+ {f}% · RAF-DB {r}%"),
    ("setuptab", "technical", "Technical details (for the report)", "وردەکاری تەکنیکی (بۆ ڕاپۆرت)",
     "Butiran teknikal (untuk laporan)"),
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
