# ============================================================
# SMART CLASSROOM - texts of v1.3.1: plain-word summary cards and "Show details" on the AI Model page,
# "Share with Head of Department" (QR code) on the Live Monitor, and the phone menu button.
# Adds them to translations/extra_translations.json, then run tools\build_translations.py.
# Kurdish and Malay were written by Claude: they must be CHECKED by a native speaker.
#   python tools\translations\add_v131_texts.py
# ============================================================

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from add_part1_texts import PATH          # noqa: E402  (same file, same format)

T = [
    # ---- AI Model page: summary cards (numbers from web/model_intelligence.plain_summary) ----
    ("model", "plain_title", "In plain words", "بە وشەی سادە", "Dalam bahasa mudah"),
    ("model", "plain_sub", "A short summary of the numbers below · the full tables are under Show details",
     "کورتەیەکی ژمارەکانی خوارەوە · خشتە تەواوەکان لە ژێر پیشاندانی وردەکاری دان",
     "Ringkasan pendek nombor di bawah · jadual penuh di bawah Tunjuk butiran"),
    ("model", "plain_best", "Reads best", "باشترین خوێندنەوە", "Paling mudah dibaca"),
    ("model", "plain_best_foot", "F1 {a}% and {b}% on {n} {test} test faces",
     "F1 {a}% و {b}% لەسەر {n} ڕووخساری تاقیکردنەوەی {test}",
     "F1 {a}% dan {b}% pada {n} wajah ujian {test}"),
    ("model", "plain_weak", "Hardest to read", "قورسترین خوێندنەوە", "Paling sukar dibaca"),
    ("model", "plain_weak_foot", "F1 {a}% and {b}% · most often read as {x} and {y}",
     "F1 {a}% و {b}% · زۆرجار وەک {x} و {y} دەخوێندرێنەوە",
     "F1 {a}% dan {b}% · paling kerap dibaca sebagai {x} dan {y}"),
    ("model", "plain_change", "Latest model change", "دوایین گۆڕانی مۆدێل", "Perubahan model terkini"),
    ("model", "plain_change_foot", "Compared with {old}: {better} results better, {worse} worse.",
     "بەراورد بە {old}: {better} ئەنجام باشتر، {worse} خراپتر.",
     "Berbanding {old}: {better} keputusan lebih baik, {worse} lebih teruk."),
    ("model", "plain_gain", "Biggest gain", "گەورەترین باشبوون", "Kenaikan terbesar"),
    ("model", "plain_drop", "Biggest drop", "گەورەترین دابەزین", "Penurunan terbesar"),
    ("model", "plain_room", "In a classroom", "لە پۆلدا", "Di dalam kelas"),
    ("model", "plain_room_value", "Front faces {front}%", "ڕووخساری ڕووبەڕوو {front}%", "Wajah depan {front}%"),
    ("model", "plain_room_pose", "Full side view {profile}%", "دیمەنی لای تەواو {profile}%", "Pandangan sisi penuh {profile}%"),
    ("model", "plain_room_light", "dark room {dark}% (normal light {normal}%)",
     "ژووری تاریک {dark}% (ڕووناکی ئاسایی {normal}%)", "bilik gelap {dark}% (cahaya biasa {normal}%)"),
    ("model", "plain_room_speed", "{fps} FPS with {faces} faces", "{fps} FPS لەگەڵ {faces} ڕووخسار",
     "{fps} FPS dengan {faces} wajah"),
    ("model", "plain_measured", "measured up to {date}", "پێوانەکراوە تا {date}", "diukur sehingga {date}"),
    ("model", "show_details", "Show details", "پیشاندانی وردەکاری", "Tunjuk butiran"),
    ("model", "hide_details", "Hide details", "شاردنەوەی وردەکاری", "Sembunyi butiran"),
    # ---- Head of Department "Live class" (admin menu) ----
    ("hodlive", "nav", "Live class", "پۆلی ڕاستەوخۆ", "Kelas langsung"),
    ("hodlive", "live_class_title", "LIVE CLASS view", "بینینی پۆلی ڕاستەوخۆ", "Paparan KELAS LANGSUNG"),
    ("hodlive", "no_live_now", "No live class right now", "ئێستا هیچ پۆلێکی ڕاستەوخۆ نییە", "Tiada kelas langsung sekarang"),
    ("hodlive", "video_waiting", "The camera picture appears here while the lesson runs.",
     "وێنەی کامێرا لێرە دەردەکەوێت کاتێک وانەکە بەڕێوە دەچێت.", "Gambar kamera muncul di sini semasa pelajaran berjalan."),
    ("hodlive", "video_unavailable", "The camera picture is shown only on the laptop and on devices on the same network. The numbers below stay live.",
     "وێنەی کامێرا تەنها لەسەر لاپتۆپەکە و ئامێرەکانی هەمان تۆڕ پیشان دەدرێت. ژمارەکانی خوارەوە ڕاستەوخۆ دەمێننەوە.",
     "Gambar kamera hanya dipaparkan pada komputer riba dan peranti dalam rangkaian yang sama. Nombor di bawah kekal langsung."),
    ("hodlive", "expression_mix", "Expression mix", "تێکەڵەی دەربڕینەکان", "Campuran ekspresi"),
    ("hodlive", "faces_now", "faces now", "ڕووخسارەکانی ئێستا", "wajah sekarang"),
    ("hodlive", "camera_on", "Camera connected · {fps} fps", "کامێرا پەیوەستە · {fps} fps", "Kamera disambung · {fps} fps"),
    ("messages", "only_own_teacher", "Only the teacher of the running lesson can change it.",
     "تەنها مامۆستای وانە بەڕێوەچووەکە دەتوانێت بیگۆڕێت.", "Hanya guru pelajaran yang sedang berjalan boleh mengubahnya."),
    ("messages", "admin_other_device", "On another device the Head of Department can only watch. Start, stop and the camera work only on the laptop that runs the dashboard.",
     "لەسەر ئامێرێکی تر سەرۆکی بەش تەنها دەتوانێت سەیر بکات. دەستپێکردن، ڕاگرتن و کامێرا تەنها لەسەر ئەو لاپتۆپە کار دەکەن کە داشبۆردەکەی تێدا کار دەکات.",
     "Pada peranti lain Ketua Jabatan hanya boleh melihat. Mula, henti dan kamera hanya berfungsi pada komputer riba yang menjalankan papan pemuka."),
    # ---- "Share with Head of Department" (teacher's Live Monitor) + the LAN address for other devices ----
    ("live", "share_hod", "Share with Head of Department", "هاوبەشکردن لەگەڵ سەرۆکی بەش", "Kongsi dengan Ketua Jabatan"),
    ("live", "share_title", "Share this class with the Head of Department", "ئەم پۆلە لەگەڵ سەرۆکی بەش هاوبەش بکە",
     "Kongsi kelas ini dengan Ketua Jabatan"),
    ("common", "lan_help", "On another device, scan the QR code or type this address. localhost works only on this laptop.",
     "لەسەر ئامێرێکی تر، کۆدی QR سکان بکە یان ئەم ناونیشانە بنووسە. localhost تەنها لەسەر ئەم لاپتۆپە کار دەکات.",
     "Pada peranti lain, imbas kod QR atau taip alamat ini. localhost hanya berfungsi pada komputer riba ini."),
    ("live", "share_view_note", "The Head of Department signs in and opens Live class (view only). You then see \"Head of Department is viewing\".",
     "سەرۆکی بەش دەچێتە ژوورەوە و پۆلی ڕاستەوخۆ دەکاتەوە (تەنها بینین). ئینجا تۆ دەبینیت \"سەرۆکی بەش سەیر دەکات\".",
     "Ketua Jabatan log masuk dan membuka Kelas langsung (lihat sahaja). Anda kemudian melihat \"Ketua Jabatan sedang melihat\"."),
    ("live", "share_off_title", "LAN mode is off", "دۆخی LAN کوژاوەتەوە", "Mod LAN dimatikan"),
    ("live", "share_off_text", "Other devices cannot open the dashboard yet. The Head of Department switches on LAN mode on this laptop (System Health or Setup, Camera tab) and starts the dashboard again - or start it with START_PRESENTATION_LAN. Then this button shows the QR code.",
     "ئامێرەکانی تر هێشتا ناتوانن داشبۆردەکە بکەنەوە. سەرۆکی بەش دۆخی LAN لەسەر ئەم لاپتۆپە دادەگیرسێنێت (تەندروستی سیستەم یان ڕێکخستن، تابی کامێرا) و داشبۆردەکە دووبارە دەست پێدەکاتەوە - یان بە START_PRESENTATION_LAN دەستی پێبکە. ئینجا ئەم دوگمەیە کۆدی QR پیشان دەدات.",
     "Peranti lain belum boleh membuka papan pemuka. Ketua Jabatan menghidupkan mod LAN pada komputer riba ini (Kesihatan Sistem atau Persediaan, tab Kamera) dan memulakan semula papan pemuka - atau mulakannya dengan START_PRESENTATION_LAN. Kemudian butang ini menunjukkan kod QR."),
    ("live", "share_no_network", "LAN mode is on, but this laptop is on no local network. Connect it to the Wi-Fi or a phone hotspot.",
     "دۆخی LAN داگیرساوە، بەڵام ئەم لاپتۆپە لەسەر هیچ تۆڕێکی ناوخۆیی نییە. بە Wi-Fi یان هۆتسپۆتی مۆبایل بیبەستەوە.",
     "Mod LAN dihidupkan, tetapi komputer riba ini tidak berada pada rangkaian setempat. Sambungkannya ke Wi-Fi atau hotspot telefon."),
    ("common", "close", "Close", "داخستن", "Tutup"),
    # ---- "Share class with admin" on/off button (replaces the QR panel on the teacher's Live Monitor) ----
    ("live", "share_admin", "Share class with admin", "هاوبەشکردنی پۆل لەگەڵ بەڕێوەبەر", "Kongsi kelas dengan pentadbir"),
    ("live", "share_stop", "Stop sharing", "ڕاگرتنی هاوبەشکردن", "Henti berkongsi"),
    ("live", "share_admin_title", "While sharing is on, the Head of Department can watch this class live (view only).",
     "تا هاوبەشکردن کارایە، سەرۆکی بەش دەتوانێت ڕاستەوخۆ سەیری ئەم پۆلە بکات (تەنها بینین).",
     "Semasa perkongsian dihidupkan, Ketua Jabatan boleh menonton kelas ini secara langsung (lihat sahaja)."),
    # ---- phone screens: the sidebar becomes a menu button ----
    ("common", "menu", "Menu", "لیست", "Menu"),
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
