# ============================================================
# SMART CLASSROOM - texts of the 5 fixes (2026-11-23): photo rule for the head of department, capture status
# table, weekly reports in Records. Adds them to translations/extra_translations.json, then run
# tools\build_translations.py.  Kurdish and Malay were written by Claude: they must be CHECKED by a native speaker.
#   python tools\translations\add_fix5_texts.py
# ============================================================

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from add_part1_texts import PATH          # noqa: E402  (same file, same format)

T = [
    # ---- Fix 2: who may see a capture photo ----
    ("capture", "photo_rule",
     "Photo rule: a pending photo is seen only by the lecturer of that class. After the lecturer answers Yes, "
     "the lecturer and the Head of Department can see it in Accepted cases until it is deleted after 7 days. "
     "After No, the photo is deleted at once and nobody sees it. Every time a photo is shown, it is saved in the audit log.",
     "یاسای وێنە: وێنەیەکی چاوەڕوان تەنها مامۆستای ئەو پۆلە دەیبینێت. دوای ئەوەی مامۆستا وەڵامی بەڵێ دەداتەوە، "
     "مامۆستا و سەرۆکی بەش دەتوانن لە «حاڵەتە پەسەندکراوەکان» بیبینن تا دوای 7 ڕۆژ دەسڕدرێتەوە. "
     "دوای نەخێر، وێنەکە یەکسەر دەسڕدرێتەوە و کەس نایبینێت. هەر جارێک وێنەیەک پیشان بدرێت، لە تۆماری چاودێری (audit log) پاشەکەوت دەکرێت.",
     "Peraturan foto: foto yang belum disemak hanya dilihat oleh pensyarah kelas itu. Selepas pensyarah menjawab Ya, "
     "pensyarah dan Ketua Jabatan boleh melihatnya dalam Kes diterima sehingga ia dipadam selepas 7 hari. "
     "Selepas Tidak, foto dipadam serta-merta dan tiada sesiapa melihatnya. Setiap kali foto ditunjukkan, ia disimpan dalam log audit."),
    ("capture", "status_every_capture", "Status of every capture", "دۆخی هەموو وێنەگرتنەکان", "Status setiap tangkapan"),
    ("capture", "reviewed_by", "Reviewed by", "پێداچوونەوە لەلایەن", "Disemak oleh"),
    ("capture", "photo_col", "Photo", "وێنە", "Foto"),
    # ---- Fix 3: weekly reports ----
    ("weekly", "my_title", "My weekly summary", "پوختەی هەفتانەی من", "Ringkasan mingguan saya"),
    ("weekly", "my_subtitle", "Only your own classes · made automatically from your lessons · numbers only, estimated",
     "تەنها پۆلەکانی خۆت · خۆکارانە لە وانەکانت دروست کراوە · تەنها ژمارە، خەمڵێنراو",
     "Hanya kelas anda sendiri · dibuat secara automatik daripada pelajaran anda · nombor sahaja, anggaran"),
    ("weekly", "dept_title", "Department weekly report", "ڕاپۆرتی هەفتانەی بەش", "Laporan mingguan jabatan"),
    ("weekly", "dept_subtitle",
     "All classes · made automatically from the teachers' lessons (teachers do not have to send anything) · numbers only, estimated",
     "هەموو پۆلەکان · خۆکارانە لە وانەکانی مامۆستایان دروست کراوە (مامۆستایان پێویست ناکات هیچ بنێرن) · تەنها ژمارە، خەمڵێنراو",
     "Semua kelas · dibuat secara automatik daripada pelajaran guru (guru tidak perlu menghantar apa-apa) · nombor sahaja, anggaran"),
    ("weekly", "no_ranking", "No ranking: classes are sorted by name.", "ڕیزبەندی نییە: پۆلەکان بەپێی ناو ڕیز کراون.",
     "Tiada kedudukan: kelas disusun mengikut nama."),
    ("weekly", "trend_title", "Engagement trend per day (estimated)", "ڕەوتی بەشداری بۆ هەر ڕۆژێک (خەمڵێنراو)",
     "Trend penglibatan setiap hari (anggaran)"),
    ("weekly", "weakest_title", "Weakest moments (lowest estimated engagement)", "لاوازترین ساتەکان (کەمترین بەشداری خەمڵێنراو)",
     "Saat paling lemah (penglibatan anggaran paling rendah)"),
    ("weekly", "accepted_note", "Captures you confirmed with Yes", "ئەو وێنەگرتنانەی بە بەڵێ پشتڕاستت کردنەوە",
     "Tangkapan yang anda sahkan dengan Ya"),
    ("weekly", "no_votes_week", "No 👍/👎 answers this week.", "ئەم هەفتەیە هیچ وەڵامێکی 👍/👎 نییە.", "Tiada jawapan 👍/👎 minggu ini."),
    ("weekly", "my_classes", "My classes this week", "پۆلەکانم ئەم هەفتەیە", "Kelas saya minggu ini"),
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
