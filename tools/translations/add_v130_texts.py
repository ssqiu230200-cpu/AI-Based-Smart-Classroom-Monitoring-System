# ============================================================
# SMART CLASSROOM - texts of v1.3.0 (presentation day): Head of Department live view, "Head of Department is
# viewing" notice on the teacher's Live Monitor, and "Delete demo data" for the presentation database.
# Adds them to translations/extra_translations.json, then run tools\build_translations.py.
# Kurdish and Malay were written by Claude: they must be CHECKED by a native speaker.
#   python tools\translations\add_v130_texts.py
# ============================================================

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from add_part1_texts import PATH          # noqa: E402  (same file, same format)

T = [
    ("hodlive", "title", "Live classes", "پۆلە ڕاستەوخۆکان", "Kelas secara langsung"),
    ("hodlive", "page_title", "LIVE CLASSES view", "بینینی پۆلە ڕاستەوخۆکان", "Paparan KELAS LANGSUNG"),
    ("hodlive", "open_button", "Live classes", "پۆلە ڕاستەوخۆکان", "Kelas langsung"),
    ("hodlive", "view_only", "View only", "تەنها بینین", "Lihat sahaja"),
    ("hodlive", "every_2s", "every 2 seconds", "هەر 2 چرکە جارێک", "setiap 2 saat"),
    ("hodlive", "back", "Department weekly report", "ڕاپۆرتی هەفتانەی بەش", "Laporan mingguan jabatan"),
    ("hodlive", "no_camera_here", "No camera on this device · numbers from the teacher's camera",
     "هیچ کامێرایەک لەم ئامێرە نییە · ژمارەکان لە کامێرای مامۆستاوە", "Tiada kamera pada peranti ini · nombor daripada kamera guru"),
    ("hodlive", "running_classes", "Classes running now", "ئەو پۆلانەی ئێستا بەڕێوە دەچن", "Kelas yang sedang berjalan"),
    ("hodlive", "teacher", "Teacher", "مامۆستا", "Guru"),
    ("hodlive", "started", "Started", "دەستی پێکرد", "Bermula"),
    ("hodlive", "lesson_time", "Lesson time", "کاتی وانە", "Masa pelajaran"),
    ("hodlive", "activity", "Activity", "چالاکی", "Aktiviti"),
    ("hodlive", "loading", "Loading…", "بارکردن…", "Memuatkan…"),
    ("hodlive", "none_running", "No class is running now. A class appears here as soon as a teacher starts a lesson.",
     "ئێستا هیچ پۆلێک بەڕێوە ناچێت. کاتێک مامۆستایەک وانەیەک دەست پێدەکات، پۆلەکە لێرە دەردەکەوێت.",
     "Tiada kelas sedang berjalan. Kelas akan muncul di sini sebaik sahaja guru memulakan pelajaran."),
    ("hodlive", "open_view", "Open (view only)", "کردنەوە (تەنها بینین)", "Buka (lihat sahaja)"),
    ("hodlive", "list_note", "Opening a class shows class numbers only (no students, no pictures). The teacher sees "
     "that the Head of Department is viewing.", "کردنەوەی پۆلێک تەنها ژمارەکانی پۆل نیشان دەدات (بێ قوتابی، بێ وێنە). "
     "مامۆستاکە دەبینێت کە سەرۆکی بەش سەیر دەکات.", "Membuka kelas hanya menunjukkan nombor kelas (tiada pelajar, tiada "
     "gambar). Guru dapat melihat bahawa Ketua Jabatan sedang melihat."),
    ("hodlive", "alert_active", "Low engagement alert", "ئاگاداری بەشداری کەم", "Amaran penglibatan rendah"),
    ("hodlive", "alert_text", "— {n} of {total} students ({pct}%) are not participating (threshold {threshold}%).",
     "— {n} لە {total} قوتابی ({pct}%) بەشدار نین (سنوور {threshold}%).",
     "— {n} daripada {total} pelajar ({pct}%) tidak mengambil bahagian (had {threshold}%)."),
    ("hodlive", "ended", "This lesson has ended. Its report is ready.", "ئەم وانەیە کۆتایی هات. ڕاپۆرتەکەی ئامادەیە.",
     "Pelajaran ini telah tamat. Laporannya sudah sedia."),
    ("hodlive", "open_report", "Open the lesson report", "ڕاپۆرتی وانەکە بکەرەوە", "Buka laporan pelajaran"),
    ("hodlive", "class_mood", "Overall class mood", "باری گشتیی پۆل", "Suasana keseluruhan kelas"),
    ("hodlive", "mood_count", "{n} of {total} students", "{n} لە {total} قوتابی", "{n} daripada {total} pelajar"),
    ("hodlive", "pct_of_class", "{pct}% of the class", "{pct}% ی پۆلەکە", "{pct}% daripada kelas"),
    ("hodlive", "threshold", "Alert threshold {pct}%", "سنووری ئاگاداری {pct}%", "Had amaran {pct}%"),
    ("hodlive", "timeline", "Engagement timeline", "هێڵی کاتی بەشداری", "Garis masa penglibatan"),
    ("hodlive", "per_minute", "students per level, per minute", "قوتابی بەپێی ئاست، بۆ هەر خولەکێک",
     "pelajar mengikut tahap, setiap minit"),
    ("hodlive", "waiting_data", "Waiting for the first minute of numbers…", "چاوەڕوانی یەکەم خولەکی ژمارەکان…",
     "Menunggu minit pertama nombor…"),
    ("hodlive", "alerts_this_lesson", "Alerts in this lesson", "ئاگادارییەکانی ئەم وانەیە", "Amaran dalam pelajaran ini"),
    ("hodlive", "time", "Time", "کات", "Masa"),
    ("hodlive", "duration", "Duration", "ماوە", "Tempoh"),
    ("hodlive", "main_emotion", "Main emotion", "هەستی سەرەکی", "Emosi utama"),
    ("hodlive", "status", "Status", "دۆخ", "Status"),
    ("hodlive", "active", "Active", "چالاک", "Aktif"),
    ("hodlive", "resolved", "Resolved", "چارەسەرکرا", "Selesai"),
    ("hodlive", "no_alerts", "No alerts in this lesson so far.", "تا ئێستا هیچ ئاگادارییەک لەم وانەیەدا نییە.",
     "Tiada amaran dalam pelajaran ini setakat ini."),
    ("hodlive", "privacy_note", "Class numbers only, processed in memory on the teacher's laptop. No images, no names, "
     "no student list.", "تەنها ژمارەکانی پۆل، لە بیرگەی لاپتۆپی مامۆستادا مامەڵەیان لەگەڵ دەکرێت. بێ وێنە، بێ ناو، "
     "بێ لیستی قوتابیان.", "Nombor kelas sahaja, diproses dalam memori pada komputer riba guru. Tiada imej, tiada nama, "
     "tiada senarai pelajar."),
    ("hodlive", "all_classes", "All running classes", "هەموو پۆلە بەڕێوەچووەکان", "Semua kelas yang berjalan"),
    ("live", "hod_viewing", "Head of Department is viewing", "سەرۆکی بەش سەیر دەکات", "Ketua Jabatan sedang melihat"),
    ("health", "demo_title", "Presentation database", "داتابەیسی پێشکەشکردن", "Pangkalan data pembentangan"),
    ("health", "demo_note", "Lessons recorded on this USB during a presentation. Deleting them keeps the accounts and "
     "settings. The real database on the development laptop is never touched.",
     "ئەو وانانەی لە کاتی پێشکەشکردندا لەم USB یە تۆمارکراون. سڕینەوەیان هەژمار و ڕێکخستنەکان دەهێڵێتەوە. "
     "داتابەیسی ڕاستەقینە لە لاپتۆپی گەشەپێدان هەرگیز دەستی لێنادرێت.",
     "Pelajaran yang direkodkan pada USB ini semasa pembentangan. Memadamnya mengekalkan akaun dan tetapan. "
     "Pangkalan data sebenar pada komputer riba pembangunan tidak pernah disentuh."),
    ("health", "demo_count", "{n} demo lessons saved", "{n} وانەی نموونەیی پاشەکەوتکراوە", "{n} pelajaran demo disimpan"),
    ("health", "demo_delete", "Delete demo data", "سڕینەوەی داتای نموونەیی", "Padam data demo"),
    ("health", "demo_confirm", "Delete all {n} demo lessons from the presentation database? Accounts and settings stay. "
     "This cannot be undone.", "هەموو {n} وانە نموونەییەکە لە داتابەیسی پێشکەشکردن بسڕدرێنەوە؟ هەژمار و ڕێکخستنەکان "
     "دەمێننەوە. ناتوانرێت بگەڕێندرێتەوە.", "Padam kesemua {n} pelajaran demo daripada pangkalan data pembentangan? Akaun "
     "dan tetapan kekal. Ini tidak boleh dibatalkan."),
    ("health", "demo_deleted", "Demo data deleted ({n} lessons).", "داتای نموونەیی سڕایەوە ({n} وانە).",
     "Data demo dipadam ({n} pelajaran)."),
    ("health", "demo_running", "Stop the running lesson first.", "سەرەتا وانە بەڕێوەچووەکە ڕابگرە.",
     "Hentikan pelajaran yang sedang berjalan dahulu."),
    ("health", "demo_not_confirmed", "Nothing was deleted: the confirmation is missing.",
     "هیچ شتێک نەسڕایەوە: پشتڕاستکردنەوە نییە.", "Tiada apa-apa dipadam: pengesahan tiada."),
    ("login", "remember_this_computer", "Remember me on this computer", "لەسەر ئەم کۆمپیوتەرە لەبیرم بێت",
     "Ingat saya di komputer ini"),
    ("messages", "signed_out_remember", "Your remembered sign-in ended after {n} hours. Please sign in again.",
     "چوونەژوورەوەی لەبیرکراو دوای {n} کاتژمێر کۆتایی هات. تکایە دووبارە بچۆ ژوورەوە.",
     "Log masuk yang diingati telah tamat selepas {n} jam. Sila log masuk semula."),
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
