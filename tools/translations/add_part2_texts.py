# ============================================================
# SMART CLASSROOM - adds the Part 2 texts (capture status panel, Yes-rate on the Review page)
# to translations/extra_translations.json, then run tools\build_translations.py.
# Kurdish and Malay were written by Claude: they must be CHECKED by a native speaker.
#   python tools\translations\add_part2_texts.py
# ============================================================

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from add_part1_texts import PATH          # noqa: E402  (same file, same format)

import json                                # noqa: E402

T = [
    ("capstatus", "title", "Capture status", "دۆخی وێنەگرتن", "Status tangkapan"),
    ("capstatus", "on", "Capture ON", "وێنەگرتن کارایە", "Tangkapan HIDUP"),
    ("capstatus", "off", "Capture OFF", "وێنەگرتن ناکارایە", "Tangkapan MATI"),
    ("capstatus", "paused", "Capture paused", "وێنەگرتن ڕاگیراوە", "Tangkapan dijeda"),
    ("capstatus", "starts_with_lesson", "Capture starts with the lesson", "وێنەگرتن لەگەڵ وانەکە دەست پێدەکات",
     "Tangkapan bermula bersama kuliah"),
    ("capstatus", "off_gate", "Capture OFF · gate OFF: {gate}", "وێنەگرتن ناکارایە · دەروازە داخراوە: {gate}",
     "Tangkapan MATI · pintu MATI: {gate}"),
    ("capstatus", "gate_department", "department switch", "سویچی بەش", "suis jabatan"),
    ("capstatus", "gate_class", "class not allowed", "پۆلەکە ڕێگەپێدراو نییە", "kelas tidak dibenarkan"),
    ("capstatus", "gate_lesson", "not chosen for this lesson", "بۆ ئەم وانەیە هەڵنەبژێردراوە",
     "tidak dipilih untuk kuliah ini"),
    ("capstatus", "gate_demo", "demo mode", "دۆخی نمایشی", "mod demo"),
    ("capstatus", "count_line", "{n} captures in this lesson", "{n} وێنە لەم وانەیەدا", "{n} tangkapan dalam kuliah ini"),
    ("capstatus", "last_at", "last at {time}", "دوایین لە {time}", "terakhir pada {time}"),
    ("capstatus", "why_line", "Last negative emotion ({emotion}, {time}) not captured: {reason}",
     "دوایین هەستی نەرێنی ({emotion}، {time}) وێنەی نەگیرا: {reason}",
     "Emosi negatif terakhir ({emotion}, {time}) tidak ditangkap: {reason}"),
    ("capstatus", "nothing_yet", "No negative emotion seen yet.", "هێشتا هیچ هەستێکی نەرێنی نەبینراوە.",
     "Belum ada emosi negatif dilihat."),
    ("capstatus", "reason_low_confidence", "confidence too low ({value})", "دڵنیایی زۆر کەمە ({value})",
     "keyakinan terlalu rendah ({value})"),
    ("capstatus", "reason_waiting", "waiting for a second read", "چاوەڕێی خوێندنەوەی دووەم", "menunggu bacaan kedua"),
    ("capstatus", "reason_dark", "too dark", "زۆر تاریکە", "terlalu gelap"),
    ("capstatus", "reason_bright", "too bright", "زۆر ڕووناکە", "terlalu terang"),
    ("capstatus", "reason_blurry", "blurred", "ناڕوونە", "kabur"),
    ("capstatus", "reason_small", "too far (face too small)", "زۆر دوورە (ڕووخسار زۆر بچووکە)",
     "terlalu jauh (wajah terlalu kecil)"),
    ("capstatus", "reason_turned", "face turned", "ڕووخسار وەرگێڕدراوە", "wajah berpaling"),
    ("capstatus", "reason_cooldown", "cooldown (60 s for this face)", "چاوەڕوانی (٦٠ چرکە بۆ ئەم ڕووخسارە)",
     "tempoh bertenang (60 s untuk wajah ini)"),
    ("capstatus", "reason_limit", "lesson limit reached", "سنووری وانەکە گەیشت", "had kuliah dicapai"),
    ("capstatus", "yes_rate_title", "Teachers' answers per emotion (numbers only)",
     "وەڵامی مامۆستایان بۆ هەر هەستێک (تەنها ژمارە)", "Jawapan pensyarah bagi setiap emosi (nombor sahaja)"),
    ("capstatus", "yes_rate_note", "A \"No\" raises only that emotion's threshold. No images are used for learning.",
     "«نەخێر» تەنها سنووری ئەو هەستە بەرز دەکاتەوە. هیچ وێنەیەک بۆ فێربوون بەکارناهێنرێت.",
     "\"Tidak\" hanya menaikkan ambang emosi itu. Tiada imej digunakan untuk pembelajaran."),
    ("capstatus", "yes", "Yes", "بەڵێ", "Ya"),
    ("capstatus", "no", "No", "نەخێر", "Tidak"),
    ("capstatus", "yes_rate", "Yes-rate", "ڕێژەی بەڵێ", "Kadar Ya"),
    ("capstatus", "threshold_now", "Threshold now", "سنووری ئێستا", "Ambang sekarang"),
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
