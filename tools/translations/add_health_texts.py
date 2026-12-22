# ============================================================
# SMART CLASSROOM - adds the Health page + AI Model Supervisor + LAN mode texts
# to translations/extra_translations.json, then run tools\build_translations.py.
# Kurdish and Malay were written by Claude: they must be CHECKED by a native speaker.
#   python tools\translations\add_health_texts.py
# ============================================================

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from add_part1_texts import PATH          # noqa: E402  (same file, same format)

H = "health"
T = [
    (H, "nav", "System health", "تەندروستی سیستەم", "Kesihatan sistem"),
    (H, "title", "SYSTEM HEALTH", "تەندروستی سیستەم", "KESIHATAN SISTEM"),
    (H, "subtitle", "Laptop, camera and AI model now. Updated every {seconds} s.",
     "لاپتۆپ، کامێرا و مۆدێلی AI ئێستا. هەموو {seconds} چرکەیەک نوێ دەکرێتەوە.",
     "Komputer riba, kamera dan model AI sekarang. Dikemas kini setiap {seconds} s."),
    (H, "numbers_only", "Numbers only · no images", "تەنها ژمارە · هیچ وێنەیەک نییە", "Nombor sahaja · tiada imej"),
    (H, "status_green", "Green", "سەوز", "Hijau"),
    (H, "status_yellow", "Yellow", "زەرد", "Kuning"),
    (H, "status_red", "Red", "سوور", "Merah"),
    (H, "reason_ok", "Everything works normally.", "هەموو شتێک بە ئاسایی کار دەکات.", "Semuanya berfungsi seperti biasa."),
    (H, "reason_ready", "Everything is ready. No lesson is running now.",
     "هەموو شتێک ئامادەیە. ئێستا هیچ وانەیەک بەڕێوە ناچێت.", "Semuanya sedia. Tiada kuliah sedang berjalan."),
    (H, "reason_camera", "The camera is not connected: check the cable, or close other apps that use it.",
     "کامێرا پەیوەست نییە: کێبڵەکە بپشکنە، یان ئەپەکانی تر کە بەکاری دەهێنن دابخە.",
     "Kamera tidak bersambung: periksa kabel, atau tutup aplikasi lain yang menggunakannya."),
    (H, "reason_cpu_full", "The processor is fully busy: close other programs.",
     "پرۆسێسەر بە تەواوی سەرقاڵە: پرۆگرامەکانی تر دابخە.", "Pemproses sibuk sepenuhnya: tutup program lain."),
    (H, "reason_ram_full", "The memory is almost full: close other programs.",
     "بیرگە نزیکەی پڕە: پرۆگرامەکانی تر دابخە.", "Memori hampir penuh: tutup program lain."),
    (H, "reason_very_slow", "Processing is very slow (under 2 FPS): close other programs.",
     "پرۆسێسکردن زۆر هێواشە (کەمتر لە ٢ FPS): پرۆگرامەکانی تر دابخە.",
     "Pemprosesan sangat perlahan (bawah 2 FPS): tutup program lain."),
    (H, "reason_cpu_busy", "The processor is very busy: the live results may come later.",
     "پرۆسێسەر زۆر سەرقاڵە: لەوانەیە ئەنجامە ڕاستەوخۆکان دواتر بێن.",
     "Pemproses sangat sibuk: keputusan langsung mungkin lewat."),
    (H, "reason_ram_busy", "The memory is nearly full: close programs you do not need.",
     "بیرگە خەریکە پڕ دەبێت: ئەو پرۆگرامانەی پێویستت پێیان نییە دابخە.",
     "Memori hampir penuh: tutup program yang tidak diperlukan."),
    (H, "reason_slow", "Processing is slow (under 4 FPS).", "پرۆسێسکردن هێواشە (کەمتر لە ٤ FPS).",
     "Pemprosesan perlahan (bawah 4 FPS)."),
    (H, "reason_late", "The live picture is more than 1 second late.", "وێنەی ڕاستەوخۆ زیاتر لە ١ چرکە دواکەوتووە.",
     "Gambar langsung lewat lebih daripada 1 saat."),
    (H, "reason_backup", "No backup in the last 7 days: run tools\\backup_database.py.",
     "لە ٧ ڕۆژی ڕابردوودا هیچ پاشەکەوتێک نییە: tools\\database\\backup_database.py جێبەجێ بکە.",
     "Tiada sandaran dalam 7 hari lepas: jalankan tools\\backup_database.py."),
    (H, "laptop", "Laptop", "لاپتۆپ", "Komputer riba"),
    (H, "cpu", "CPU", "CPU", "CPU"),
    (H, "ram", "RAM", "RAM", "RAM"),
    (H, "ram_line", "{pct}% used · app {mb} MB of {gb} GB", "{pct}% بەکارهاتووە · ئەپ {mb} MB لە {gb} GB",
     "{pct}% digunakan · aplikasi {mb} MB daripada {gb} GB"),
    (H, "uptime", "Running for", "ماوەی کارکردن", "Berjalan selama"),
    (H, "hours_minutes", "{h} h {m} min", "{h} کاتژمێر {m} خولەک", "{h} j {m} min"),
    (H, "minutes", "{m} min", "{m} خولەک", "{m} min"),
    (H, "camera", "Camera", "کامێرا", "Kamera"),
    (H, "camera_connected", "Connected", "پەیوەستە", "Bersambung"),
    (H, "resolution", "Resolution", "ڕوونی وێنە", "Resolusi"),
    (H, "camera_fps", "Camera FPS", "FPSی کامێرا", "FPS kamera"),
    (H, "no_lesson", "no lesson", "هیچ وانەیەک نییە", "tiada kuliah"),
    (H, "yes", "yes", "بەڵێ", "ya"),
    (H, "no", "no", "نەخێر", "tidak"),
    (H, "processing", "Processing", "پرۆسێسکردن", "Pemprosesan"),
    (H, "processing_fps", "Processing FPS", "FPSی پرۆسێسکردن", "FPS pemprosesan"),
    (H, "ms_per_face", "Time per face", "کات بۆ هەر ڕووخسارێک", "Masa setiap wajah"),
    (H, "delay", "Delay", "دواکەوتن", "Kelewatan"),
    (H, "model_set", "Live model set", "کۆمەڵە مۆدێلی ڕاستەوخۆ", "Set model langsung"),
    (H, "data", "Data", "داتا", "Data"),
    (H, "database_size", "Database size", "قەبارەی داتابەیس", "Saiz pangkalan data"),
    (H, "last_backup", "Last backup", "دوایین پاشەکەوت", "Sandaran terakhir"),
    (H, "never", "never", "هەرگیز", "tiada"),
    (H, "lan_title", "LAN mode (open by IP on the same Wi-Fi)", "دۆخی LAN (کردنەوە بە IP لەسەر هەمان Wi-Fi)",
     "Mod LAN (buka dengan IP pada Wi-Fi yang sama)"),
    (H, "lan_switch", "Allow other devices on the same Wi-Fi", "ڕێگە بە ئامێرەکانی تر لەسەر هەمان Wi-Fi بدە",
     "Benarkan peranti lain pada Wi-Fi yang sama"),
    (H, "lan_restart", "Saved. Close and open the dashboard again to use it.",
     "پاشەکەوت کرا. داشبۆرد دابخە و دووبارە بیکەرەوە بۆ بەکارهێنانی.",
     "Disimpan. Tutup dan buka semula papan pemuka untuk menggunakannya."),
    (H, "lan_open", "On a phone or laptop on the same Wi-Fi, scan the code or open:",
     "لەسەر مۆبایل یان لاپتۆپێک لەسەر هەمان Wi-Fi، کۆدەکە سکان بکە یان بیکەرەوە:",
     "Pada telefon atau komputer riba di Wi-Fi yang sama, imbas kod atau buka:"),
    (H, "lan_note", "Sign-in is still needed. Admin pages stay admin only. Internet addresses are refused.",
     "چوونەژوورەوە هێشتا پێویستە. پەڕەکانی بەڕێوەبەر تەنها بۆ بەڕێوەبەرن. ناونیشانەکانی ئینتەرنێت ڕەتدەکرێنەوە.",
     "Log masuk masih diperlukan. Halaman pentadbir kekal untuk pentadbir sahaja. Alamat internet ditolak."),
    (H, "lan_no_network", "LAN mode is on, but this laptop is on no local network.",
     "دۆخی LAN کارایە، بەڵام ئەم لاپتۆپە لەسەر هیچ تۆڕێکی ناوخۆیی نییە.",
     "Mod LAN hidup, tetapi komputer riba ini tiada pada rangkaian tempatan."),
    (H, "lan_off_note", "OFF: only this laptop can open the dashboard.",
     "ناکارا: تەنها ئەم لاپتۆپە دەتوانێت داشبۆرد بکاتەوە.",
     "MATI: hanya komputer riba ini boleh membuka papan pemuka."),
    (H, "supervisor_title", "AI Model Supervisor", "چاودێری مۆدێلی AI", "Penyelia Model AI"),
    (H, "supervisor_note", "How well the model can read faces now. It only shows and warns: nothing changes by itself.",
     "مۆدێلەکە ئێستا تا چەند باش ڕووخسار دەخوێنێتەوە. تەنها پیشان دەدات و ئاگادار دەکاتەوە: هیچ شتێک خۆی ناگۆڕێت.",
     "Sejauh mana model boleh membaca wajah sekarang. Ia hanya menunjuk dan memberi amaran: tiada yang berubah sendiri."),
    (H, "this_lesson", "This lesson", "ئەم وانەیە", "Kuliah ini"),
    (H, "last_10_min", "Last 10 min", "دوایین ١٠ خولەک", "10 min terakhir"),
    (H, "face_reads", "Face reads", "خوێندنەوەی ڕووخسار", "Bacaan wajah"),
    (H, "low_confidence", "Low confidence (under 50%)", "دڵنیایی کەم (کەمتر لە ٥٠%)", "Keyakinan rendah (bawah 50%)"),
    (H, "skipped", "Skipped", "پشتگوێخراو", "Dilangkau"),
    (H, "skipped_dark", "too dark", "زۆر تاریک", "terlalu gelap"),
    (H, "skipped_blurry", "blurred", "ناڕوون", "kabur"),
    (H, "skipped_small", "too small", "زۆر بچووک", "terlalu kecil"),
    (H, "far", "Far", "دوور", "Jauh"),
    (H, "side", "Side faces (shown with \"?\")", "ڕووخساری لاتەنیشت (بە «?» پیشان دەدرێت)",
     "Wajah sisi (ditunjuk dengan \"?\")"),
    (H, "agree", "v3 and v6-arch agree", "v3 و v6-arch هاوڕان", "v3 dan v6-arch bersetuju"),
    (H, "emotion_mix", "Mix of the 7 emotions", "تێکەڵەی ٧ هەستەکە", "Campuran 7 emosi"),
    (H, "capture_title", "Capture: Yes-rate and threshold per emotion", "وێنەگرتن: ڕێژەی بەڵێ و سنوور بۆ هەر هەستێک",
     "Tangkapan: kadar Ya dan ambang bagi setiap emosi"),
    (H, "not_enough", "Not enough face reads yet for warnings.", "هێشتا خوێندنەوەی ڕووخساری پێویست نییە بۆ ئاگادارکردنەوە.",
     "Belum cukup bacaan wajah untuk amaran."),
    (H, "no_warnings", "No warnings in the last 10 minutes.", "لە دوایین ١٠ خولەکدا هیچ ئاگادارکردنەوەیەک نییە.",
     "Tiada amaran dalam 10 minit terakhir."),
    (H, "warn_dark", "Light is too low: turn on the lights or open the curtains.",
     "ڕووناکی زۆر کەمە: گڵۆپەکان هەڵبکە یان پەردەکان بکەرەوە.",
     "Cahaya terlalu rendah: hidupkan lampu atau buka langsir."),
    (H, "warn_blurry", "Many faces are blurred: keep the camera still, clean the lens or add light.",
     "زۆر ڕووخسار ناڕوونن: کامێرا جێگیر بکە، لێنزەکە پاک بکەرەوە یان ڕووناکی زیاد بکە.",
     "Banyak wajah kabur: pastikan kamera tidak bergerak, bersihkan kanta atau tambah cahaya."),
    (H, "warn_small", "Many faces are too small: move the camera closer or use a higher resolution.",
     "زۆر ڕووخسار زۆر بچووکن: کامێرا نزیکتر بکەرەوە یان ڕوونییەکی بەرزتر بەکاربهێنە.",
     "Banyak wajah terlalu kecil: dekatkan kamera atau guna resolusi lebih tinggi."),
    (H, "warn_far", "Many faces are far away: move the camera closer to the students.",
     "زۆر ڕووخسار دوورن: کامێرا لە قوتابیان نزیکتر بکەرەوە.",
     "Banyak wajah jauh: dekatkan kamera kepada pelajar."),
    (H, "warn_side", "Many students look away from the camera: put the camera at the front of the room.",
     "زۆر قوتابی سەیری لای تر دەکەن: کامێرا لە پێشەوەی پۆلەکە دابنێ.",
     "Ramai pelajar memandang ke arah lain: letakkan kamera di hadapan bilik."),
    (H, "warn_unsure", "The model is often unsure: check the light and the camera angle.",
     "مۆدێلەکە زۆرجار دڵنیا نییە: ڕووناکی و گۆشەی کامێرا بپشکنە.",
     "Model sering tidak pasti: periksa cahaya dan sudut kamera."),
    (H, "warn_disagree", "The two models (v3 and v6-arch) often disagree: treat the emotions with care.",
     "دوو مۆدێلەکە (v3 و v6-arch) زۆرجار هاوڕا نین: بە وریاییەوە سەیری هەستەکان بکە.",
     "Kedua-dua model (v3 dan v6-arch) sering tidak bersetuju: lihat emosi dengan berhati-hati."),
    (H, "warn_one_emotion", "Almost all reads are one emotion: check that the results look right.",
     "نزیکەی هەموو خوێندنەوەکان یەک هەستن: بپشکنە کە ئەنجامەکان دروست دیارن.",
     "Hampir semua bacaan ialah satu emosi: periksa keputusan kelihatan betul."),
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
