# ============================================================
# SMART CLASSROOM - texts of v1.4.0: "Watch Live Class", "Open My Camera", the automatic sharing with the Head of
# Department, and the clearer Capture / "students informed" hints in the Start window.
# Adds them to translations/extra_translations.json, then run tools\build_translations.py.
# The Kurdish and Malay texts are drafts: they must be CHECKED by a native speaker.
#   python tools\translations\add_v140_texts.py
# ============================================================

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from add_part1_texts import PATH          # noqa: E402  (same file, same format)

T = [
    ("hodlive", "watch_button", "Watch Live Class", "سەیرکردنی پۆلی ڕاستەوخۆ", "Tonton Kelas Langsung"),
    ("hodlive", "my_camera", "Open My Camera", "کردنەوەی کامێراکەم", "Buka Kamera Saya"),
    ("hodlive", "choose_class", "Choose a class to watch", "پۆلێک هەڵبژێرە بۆ سەیرکردن", "Pilih kelas untuk ditonton"),
    ("hodlive", "live_now", "LIVE", "ڕاستەوخۆ", "LANGSUNG"),
    ("hodlive", "auto_note", "Active lessons appear here by themselves. You watch only: the teacher keeps control of the lesson and sees that you are viewing.",
     "وانە چالاکەکان خۆیان لێرە دەردەکەون. تەنها سەیر دەکەیت: مامۆستا کۆنترۆڵی وانەکەی لایە و دەبینێت کە تۆ سەیر دەکەیت.",
     "Pelajaran aktif muncul di sini secara automatik. Anda hanya menonton: guru mengawal pelajaran dan nampak bahawa anda sedang melihat."),
    ("hodlive", "privacy_note_live", "The picture and the numbers come live from the teacher's laptop. Nothing is saved on this device. No names, no student list.",
     "وێنەکە و ژمارەکان ڕاستەوخۆ لە لاپتۆپی مامۆستاوە دێن. هیچ شتێک لەسەر ئەم ئامێرە پاشەکەوت ناکرێت. نە ناو، نە لیستی خوێندکاران.",
     "Gambar dan nombor datang secara langsung dari komputer riba guru. Tiada apa-apa disimpan pada peranti ini. Tiada nama, tiada senarai pelajar."),
    ("hodlive", "teacher_lesson_running", "A teacher's lesson is running on this laptop. Your camera can start when it has ended.",
     "وانەی مامۆستایەک لەسەر ئەم لاپتۆپە بەڕێوە دەچێت. کامێراکەت دەتوانێت دوای کۆتایی هاتنی دەست پێبکات.",
     "Pelajaran seorang guru sedang berjalan pada komputer riba ini. Kamera anda boleh bermula selepas ia tamat."),
    ("hodlive", "viewing_title", "Head of Department is viewing", "سەرۆکی بەش سەیر دەکات", "Ketua Jabatan sedang melihat"),
    ("hodlive", "viewing_text", "They can watch this lesson live, but cannot change it.",
     "دەتوانێت ڕاستەوخۆ سەیری ئەم وانەیە بکات، بەڵام ناتوانێت بیگۆڕێت.",
     "Mereka boleh menonton pelajaran ini secara langsung, tetapi tidak boleh mengubahnya."),
    ("live", "share_auto_title", "The Head of Department can watch this lesson live (view only). Press to stop sharing this lesson.",
     "سەرۆکی بەش دەتوانێت ڕاستەوخۆ سەیری ئەم وانەیە بکات (تەنها بینین). دایبگرە بۆ ڕاگرتنی هاوبەشکردنی ئەم وانەیە.",
     "Ketua Jabatan boleh menonton pelajaran ini secara langsung (lihat sahaja). Tekan untuk berhenti berkongsi pelajaran ini."),
    ("live", "not_informed_yet", "You have not confirmed yet that the students were informed. Do this first in {link}Settings & Help{/link}.",
     "هێشتا پشتڕاستت نەکردووەتەوە کە خوێندکاران ئاگادار کراونەتەوە. سەرەتا لە {link}ڕێکخستن و یارمەتی{/link} ئەمە بکە.",
     "Anda belum mengesahkan bahawa pelajar telah dimaklumkan. Lakukan ini dahulu di {link}Tetapan & Bantuan{/link}."),
    ("capture", "class_not_allowed_head", "Capture is switched off for this class. The Head of Department can allow it: Manage teachers → Capture allowed.",
     "گرتن بۆ ئەم پۆلە کوژاوەتەوە. سەرۆکی بەش دەتوانێت ڕێگەی پێبدات: بەڕێوەبردنی مامۆستایان ← ڕێگەپێدراوی گرتن.",
     "Tangkapan dimatikan untuk kelas ini. Ketua Jabatan boleh membenarkannya: Urus guru → Tangkapan dibenarkan."),
    ("messages", "camera_choice_other_device", "The camera can be changed only on the laptop that runs the dashboard.",
     "کامێرا تەنها لەسەر ئەو لاپتۆپە دەگۆڕدرێت کە داشبۆردەکە کار پێدەکات.",
     "Kamera hanya boleh ditukar pada komputer riba yang menjalankan papan pemuka."),
    ("messages", "no_lesson_is_running", "No lesson is running.", "هیچ وانەیەک بەڕێوە ناچێت.",
     "Tiada pelajaran sedang berjalan."),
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
