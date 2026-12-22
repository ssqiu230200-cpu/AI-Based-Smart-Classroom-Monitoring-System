# ============================================================
# SMART CLASSROOM - texts of Jobs 0-6 (2026-11-22/23): v3 + v6b live, capture review, AI Coach, learning
# states, new numbers, new look. Adds them to translations/extra_translations.json, then run
# tools\build_translations.py.  Kurdish and Malay were written by Claude: they must be CHECKED by a native speaker.
#   python tools\translations\add_jobs_texts.py
# ============================================================

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from add_part1_texts import PATH          # noqa: E402  (same file, same format)

T = [
    # ---- Job 0: v3 + v6b live (AI Model page) ----
    ("model", "pill_mix_v6b",
     "My own CNNs v3 + v6b: v3 (FER2013) + v6b (fine-tuned on FER+, RAF-DB and KDEF incl. side faces) · the same mix runs the Live Monitor",
     "مۆدێلەکانی خۆم v3 + v6b: v3 (FER2013) + v6b (ڕاهێنراو لەسەر FER+، RAF-DB و KDEF لەگەڵ ڕووخساری لاتەنیشت) · هەمان تێکەڵە چاودێری ڕاستەوخۆ بەڕێوەدەبات",
     "CNN saya sendiri v3 + v6b: v3 (FER2013) + v6b (dilatih lanjut dengan FER+, RAF-DB dan KDEF termasuk wajah sisi) · gabungan yang sama menjalankan Pemantauan Langsung"),
    ("model", "speed_25_foot_v6b", "{ms} ms delay · same test with v3 + v6-arch (previous): {old} FPS · CPU only",
     "{ms} میلیچرکە دواکەوتن · هەمان تاقیکردنەوە لەگەڵ v3 + v6-arch (پێشوو): {old} وێنە لە چرکەیەکدا · تەنها پرۆسێسەر",
     "Kelewatan {ms} ms · ujian sama dengan v3 + v6-arch (sebelum ini): {old} FPS · CPU sahaja"),
    ("model", "side_card", "Side faces (90°)", "ڕووخساری لاتەنیشت (90°)", "Wajah sisi (90°)"),
    ("model", "side_foot", "Macro-F1 {f}% · previous {old}% · KDEF test people, never trained on",
     "Macro-F1 {f}% · پێشوو {old}% · کەسانی تاقیکردنەوەی KDEF، هەرگیز ڕاهێنانیان پێنەکراوە",
     "Macro-F1 {f}% · sebelum ini {old}% · orang ujian KDEF, tidak pernah dilatih"),
    ("model", "up_kdef90", "KDEF 90° (full side faces)", "KDEF 90° (ڕووخساری تەواو لاتەنیشت)", "KDEF 90° (wajah sisi penuh)"),
    ("model", "v6b_title", "Side-face model: previous vs now", "مۆدێلی ڕووخساری لاتەنیشت: پێشوو بەراورد بە ئێستا",
     "Model wajah sisi: sebelum ini berbanding sekarang"),
    ("model", "v6b_weak_title", "F1 of the weak emotions (FER+ · KDEF 45°)", "F1 ی هەستە لاوازەکان (FER+ · KDEF 45°)",
     "F1 emosi lemah (FER+ · KDEF 45°)"),
    ("model", "angry_as_sad", "Angry read as sad (FER+ · KDEF 0° · 45°)", "تووڕە وەک خەمبار خوێنرایەوە (FER+ · KDEF 0° · 45°)",
     "Marah dibaca sebagai sedih (FER+ · KDEF 0° · 45°)"),
    ("model", "v6b_hint",
     "v6b = a new copy of v6-arch, also trained on KDEF side faces (90°) of the training people; angry drawn 1.3× as often. "
     "Weights and bias tuned on validation faces only. Up to 60° the emotion is shown normally, beyond 60° with \"?\". All values in %.",
     "v6b = کۆپییەکی نوێی v6-arch، هەروەها ڕاهێنراو لەسەر ڕووخساری لاتەنیشتی KDEF (90°) ی کەسانی ڕاهێنان؛ تووڕە 1.3 هێندە زیاتر. "
     "کێش و لاری تەنها لەسەر ڕووخساری پشکنین ڕێکخران. تا 60° هەست بە ئاسایی پیشان دەدرێت، لە 60° زیاتر بە \"?\". هەموو ژمارەکان بە %.",
     "v6b = salinan baharu v6-arch, juga dilatih dengan wajah sisi KDEF (90°) orang latihan; marah diambil 1.3× lebih kerap. "
     "Pemberat dan bias ditala pada wajah pengesahan sahaja. Sehingga 60° emosi ditunjuk biasa, melebihi 60° dengan \"?\". Semua nilai dalam %."),
    ("model", "angry_sad_cause",
     "Why angry is sometimes read as sad (estimated): most FER2013 angry faces shout with an open mouth. Calm anger "
     "(lowered brows, pressed lips) looks like sad on a small 48×48 grey face.",
     "بۆچی تووڕە هەندێک جار وەک خەمبار دەخوێنرێتەوە (خەمڵێنراو): زۆربەی ڕووخسارە تووڕەکانی FER2013 بە دەمی کراوە هاوار دەکەن. "
     "تووڕەیی ئارام (برۆی دابەزیو، لێوی پەستراو) لەسەر ڕووخسارێکی بچووکی خۆڵەمێشی 48×48 لە خەمبار دەچێت.",
     "Mengapa marah kadang-kadang dibaca sebagai sedih (anggaran): kebanyakan wajah marah FER2013 menjerit dengan mulut "
     "terbuka. Marah yang tenang (kening turun, bibir rapat) kelihatan seperti sedih pada wajah kelabu kecil 48×48."),
    ("model", "v6b_mix_row", "v3 + v6b tuned (live), same test", "v3 + v6b ی ڕێکخراو (ڕاستەوخۆ)، هەمان تاقیکردنەوە",
     "v3 + v6b ditala (langsung), ujian yang sama"),
    # ---- Job 1: capture review ----
    ("capture", "position", "Position: {row}, {side}", "شوێن: {row}، {side}", "Kedudukan: {row}, {side}"),
    ("capture", "row_front", "front row", "ڕیزی پێشەوە", "barisan hadapan"),
    ("capture", "row_middle", "middle row", "ڕیزی ناوەڕاست", "barisan tengah"),
    ("capture", "row_back", "back row", "ڕیزی دواوە", "barisan belakang"),
    ("capture", "side_left", "left", "چەپ", "kiri"),
    ("capture", "side_centre", "centre", "ناوەڕاست", "tengah"),
    ("capture", "side_right", "right", "ڕاست", "kanan"),
    ("capture", "hod_counts_only",
     "Head of department: counts only. Photos are shown only to the lecturer of that class.",
     "سەرۆکی بەش: تەنها ژمارەکان. وێنەکان تەنها بە مامۆستای ئەو پۆلە پیشان دەدرێن.",
     "Ketua jabatan: bilangan sahaja. Gambar hanya ditunjuk kepada pensyarah kelas itu."),
    ("capture", "counts_per_class", "Captures per class (numbers only)", "وێنەگرتن بەپێی پۆل (تەنها ژمارە)",
     "Tangkapan mengikut kelas (nombor sahaja)"),
    ("capture", "captured_col", "Captured", "گیراو", "Ditangkap"),
    ("capture", "hod_group_counts", "{n} accepted · feedback given {f}", "{n} پەسەندکراو · فیدباک دراوە {f}",
     "{n} diterima · maklum balas diberi {f}"),
    # ---- Job 3: AI Coach panel ----
    ("aicoach", "eyebrow", "TEACHING SUPPORT", "پشتگیری وانەوتنەوە", "SOKONGAN PENGAJARAN"),
    ("aicoach", "title", "AI Coach", "ڕاهێنەری زیرەک", "Jurulatih AI"),
    ("aicoach", "not_running", "Start a lesson: the AI Coach then gives a tip every 30 seconds.",
     "وانەیەک دەست پێبکە: ئینجا ڕاهێنەری زیرەک هەموو ٣٠ چرکەیەک ئامۆژگارییەک دەدات.",
     "Mulakan pelajaran: Jurulatih AI kemudian memberi tip setiap 30 saat."),
    ("aicoach", "first_refresh", "Reading the class - the first tip comes within 30 seconds.",
     "خوێندنەوەی پۆل - یەکەم ئامۆژگاری لە ماوەی ٣٠ چرکەدا دێت.",
     "Membaca kelas - tip pertama dalam masa 30 saat."),
    ("aicoach", "updated_at", "Updated {time} · every 30 s", "نوێکرایەوە {time} · هەموو ٣٠ چرکە",
     "Dikemas kini {time} · setiap 30 s"),
    ("aicoach", "states_title", "Learning states (estimated)", "دۆخەکانی فێربوون (خەمڵێنراو)",
     "Keadaan pembelajaran (anggaran)"),
    ("aicoach", "states_short", "Distracted · bored · confused (estimated)", "سەرنج پەرت · بێزار · سەرلێشێواو (خەمڵێنراو)",
     "Terganggu · bosan · keliru (anggaran)"),
    ("aicoach", "states_cell", "{d}% · {b}% · {c}%", "{d}% · {b}% · {c}%", "{d}% · {b}% · {c}%"),
    ("aicoach", "states_line", "Learning states (estimated): distracted {d}% · possibly bored {b}% · possibly confused {c}%",
     "دۆخەکانی فێربوون (خەمڵێنراو): سەرنج پەرت {d}% · لەوانەیە بێزار {b}% · لەوانەیە سەرلێشێواو {c}%",
     "Keadaan pembelajaran (anggaran): terganggu {d}% · mungkin bosan {b}% · mungkin keliru {c}%"),
    ("aicoach", "distracted", "Distracted", "سەرنج پەرت", "Terganggu"),
    ("aicoach", "bored", "Possibly bored", "لەوانەیە بێزار", "Mungkin bosan"),
    ("aicoach", "confused", "Possibly confused", "لەوانەیە سەرلێشێواو", "Mungkin keliru"),
    ("aicoach", "states_note",
     "Estimated from emotion + head direction: distracted = looking away > 10 s; possibly bored = neutral and "
     "looking down or away > 60 s (not in group work or a quiz); possibly confused = sad, fear or surprise while "
     "facing the teacher > 5 s. Class % only.",
     "خەمڵێنراو لە هەست + ئاراستەی سەر: سەرنج پەرت = سەیرکردنی لایەک > ١٠ چرکە؛ لەوانەیە بێزار = ئاسایی و "
     "سەیرکردنی خوارەوە یان لایەک > ٦٠ چرکە (نەک لە کاری گرووپی یان تاقیکردنەوە)؛ لەوانەیە سەرلێشێواو = خەم، ترس "
     "یان سەرسوڕمان کاتێک ڕووی لە مامۆستایە > ٥ چرکە. تەنها % ی پۆل.",
     "Anggaran daripada emosi + arah kepala: terganggu = memandang ke tepi > 10 s; mungkin bosan = neutral dan "
     "memandang ke bawah atau ke tepi > 60 s (bukan semasa kerja berkumpulan atau kuiz); mungkin keliru = sedih, takut "
     "atau terkejut semasa menghadap guru > 5 s. % kelas sahaja."),
    ("aicoach", "note", "Class numbers only · offline · display only. 👍/👎 saves the tip and the class engagement before and after (numbers only).",
     "تەنها ژمارەی پۆل · بێ ئینتەرنێت · تەنها پیشاندان. 👍/👎 ئامۆژگارییەکە و بەشداریی پۆل پێش و دوای پاشەکەوت دەکات (تەنها ژمارە).",
     "Nombor kelas sahaja · luar talian · paparan sahaja. 👍/👎 menyimpan tip dan penglibatan kelas sebelum dan selepas (nombor sahaja)."),
    ("aicoach", "useful", "Useful", "بەسوود", "Berguna"),
    ("aicoach", "not_useful", "Not useful", "بێسوود", "Tidak berguna"),
    ("aicoach", "most_helpful", "Most helpful tips", "بەسوودترین ئامۆژگارییەکان", "Tip paling membantu"),
    ("aicoach", "change_after", "Engagement change after 5 min", "گۆڕانی بەشداری دوای ٥ خولەک",
     "Perubahan penglibatan selepas 5 min"),
    ("aicoach", "helpful_note", "Tips marked useful and followed by better engagement are suggested more often (after, not because).",
     "ئەو ئامۆژگارییانەی بە بەسوود نیشانکراون و دوایان بەشداری باشتر بووە زیاتر پێشنیار دەکرێن (دوای، نەک بەهۆی).",
     "Tip yang ditanda berguna dan diikuti penglibatan lebih baik dicadangkan lebih kerap (selepas, bukan kerana)."),
    ("aicoach", "no_votes", "No 👍/👎 answers in this lesson.", "هیچ وەڵامێکی 👍/👎 لەم وانەیەدا نییە.",
     "Tiada jawapan 👍/👎 dalam pelajaran ini."),
    ("aicoach", "tip_ask_question", "Ask the class a short question.", "پرسیارێکی کورت لە پۆل بکە.",
     "Tanya kelas satu soalan pendek."),
    ("aicoach", "tip_any_questions", "Ask: \"Any questions so far?\"", "بپرسە: \"تا ئێستا هیچ پرسیارێک هەیە؟\"",
     "Tanya: \"Ada soalan setakat ini?\""),
    ("aicoach", "tip_ask_what_helps", "Ask the class what would help.", "لە پۆل بپرسە چی یارمەتیدەر دەبێت.",
     "Tanya kelas apa yang boleh membantu."),
    ("aicoach", "tip_give_example", "Give a concrete example.", "نموونەیەکی ڕوون بهێنەرەوە.", "Berikan contoh yang konkrit."),
    ("aicoach", "tip_one_more_example", "Give one more example of this point.", "نموونەیەکی تری ئەم خاڵە بهێنەرەوە.",
     "Berikan satu lagi contoh bagi perkara ini."),
    ("aicoach", "tip_slow_down", "Slow down a little.", "کەمێک هێواشتر بڕۆ.", "Perlahankan sedikit."),
    ("aicoach", "tip_recap", "Recap the last two minutes.", "دوو خولەکی ڕابردوو کورت بکەرەوە.",
     "Ringkaskan dua minit yang lalu."),
    ("aicoach", "tip_short_break", "Take a 2-minute break.", "پشوویەکی ٢ خولەکی وەربگرە.", "Berehat 2 minit."),
    ("aicoach", "tip_stretch", "Ask everyone to stand up and stretch.", "داوا لە هەمووان بکە هەستن و خۆیان ڕابکێشن.",
     "Minta semua orang berdiri dan meregangkan badan."),
    ("aicoach", "tip_pair_task", "Give a 2-minute pair task.", "ئەرکێکی ٢ خولەکی دوو بە دوو بدە.",
     "Berikan tugasan berpasangan 2 minit."),
    ("aicoach", "tip_group_work", "Switch to group work or a demo.", "بگۆڕە بۆ کاری گرووپی یان نمایشێک.",
     "Tukar kepada kerja berkumpulan atau demo."),
    ("aicoach", "tip_keep_style", "Keep the same style.", "هەمان شێواز بپارێزە.", "Kekalkan gaya yang sama."),
    ("aicoach", "tip_check_later", "Keep going and check again in a few minutes.", "بەردەوام بە و دوای چەند خولەکێک دووبارە سەیر بکە.",
     "Teruskan dan semak semula dalam beberapa minit."),
    ("aicoach", "meaning_confused", "Some students may be confused (estimated).", "هەندێک قوتابی لەوانەیە سەرلێشێواو بن (خەمڵێنراو).",
     "Sesetengah pelajar mungkin keliru (anggaran)."),
    ("aicoach", "meaning_bored", "Some students may be bored (estimated).", "هەندێک قوتابی لەوانەیە بێزار بن (خەمڵێنراو).",
     "Sesetengah pelajar mungkin bosan (anggaran)."),
    ("aicoach", "meaning_distracted", "Some students seem distracted (estimated).", "وا دیارە هەندێک قوتابی سەرنجیان پەرتە (خەمڵێنراو).",
     "Sesetengah pelajar kelihatan terganggu (anggaran)."),
    # ---- Job 4: real numbers (login + AI Model page) ----
    ("login", "faces_n", "{n}+ faces", "{n}+ ڕووخسار", "{n}+ wajah"),
    ("login", "four_datasets", "{k} datasets", "{k} داتاسێت", "{k} set data"),
    ("login", "ferplus_accuracy", "FER+ accuracy (live model)", "وردی FER+ (مۆدێلی ڕاستەوخۆ)", "Ketepatan FER+ (model langsung)"),
    ("model", "face_totals",
     "{n} different faces in total (FER2013 + RAF-DB + KDEF; FER+ = the same pictures as FER2013, not counted twice). "
     "The live model's partner v6b was trained on {live} faces.",
     "{n} ڕووخساری جیاواز بە گشتی (FER2013 + RAF-DB + KDEF؛ FER+ = هەمان وێنەکانی FER2013، دووجار ناژمێردرێت). "
     "هاوبەشی مۆدێلی ڕاستەوخۆ v6b لەسەر {live} ڕووخسار ڕاهێنرا.",
     "{n} wajah berbeza kesemuanya (FER2013 + RAF-DB + KDEF; FER+ = gambar yang sama dengan FER2013, tidak dikira dua kali). "
     "Rakan model langsung, v6b, dilatih dengan {live} wajah."),
    ("model", "per_emotion_table", "faces per emotion", "ڕووخسار بەپێی هەست", "wajah mengikut emosi"),
    ("model", "kdef_angles", "Angles: 0° {a} · 45° {b} · 90° {c} photos.", "گۆشەکان: 0° {a} · 45° {b} · 90° {c} وێنە.",
     "Sudut: 0° {a} · 45° {b} · 90° {c} foto."),
    ("model", "side_note_uncertain", "Turned more than {n}°: emotion shown with \"?\", counts half, never captured",
     "زیاتر لە {n}° وەرگەڕاو: هەست بە \"?\" پیشان دەدرێت، نیوە دەژمێردرێت، هەرگیز وێنەی ناگیرێت",
     "Berpaling lebih daripada {n}°: emosi ditunjuk dengan \"?\", dikira separuh, tidak pernah ditangkap"),
    # server answers of the 👍/👎 buttons (translated by their English text)
    ("aicoach", "saved_msg", "Thank you - saved as numbers only.", "سوپاس - تەنها وەک ژمارە پاشەکەوت کرا.",
     "Terima kasih - disimpan sebagai nombor sahaja."),
    ("aicoach", "unknown_msg", "Unknown tip or answer.", "ئامۆژگاری یان وەڵامی نەناسراو.", "Tip atau jawapan tidak dikenali."),
]

# Existing texts whose English changed (Job 4: v3 + v6b is live now; nothing may say an old model is live)
UPDATES = [
    ("model", "ferplus_desc",
     "{b}FER+{/b} - new labels for the same FER2013 faces, each face labelled by 10 annotators; v4, v4b, v4c, v5, v6-arch and v6b learned them.",
     "{b}FER+{/b} — نیشانەی نوێ بۆ هەمان ڕووخسارەکانی FER2013، هەر ڕووخسارێک لەلایەن 10 کەسەوە نیشانە کراوە؛ v4، v4b، v4c، v5، v6-arch و v6b فێری ئەوان بوون.",
     "{b}FER+{/b} — label baharu untuk wajah FER2013 yang sama, setiap wajah dilabel oleh 10 pelabel; v4, v4b, v4c, v5, v6-arch dan v6b mempelajarinya."),
    ("model", "kdef_desc",
     "{b}KDEF{/b} - posed photos of actors at 0°, 45° and 90°; v4c and v6-arch were fine-tuned on 0° + 45°, v6b also on 90° side faces (14 people kept only for testing). Research use; only numbers are shown, never KDEF pictures (Lundqvist, Flykt & Öhman, 1998).",
     "{b}KDEF{/b} — وێنەی ئامادەکراوی ئەکتەرەکان لە 0°، 45° و 90°؛ v4c و v6-arch لەسەر 0° + 45° ڕاهێنران، v6b هەروەها لەسەر ڕووخساری لاتەنیشتی 90° (14 کەس تەنها بۆ تاقیکردنەوە هێڵرانەوە). بۆ توێژینەوە؛ تەنها ژمارە پیشان دەدرێت، هەرگیز وێنەی KDEF نا (Lundqvist, Flykt & Öhman, 1998).",
     "{b}KDEF{/b} — foto pelakon berpose pada 0°, 45° dan 90°; v4c dan v6-arch dilatih lanjut dengan 0° + 45°, v6b juga dengan wajah sisi 90° (14 orang disimpan untuk ujian sahaja). Untuk penyelidikan; hanya nombor ditunjukkan, tidak pernah gambar KDEF (Lundqvist, Flykt & Öhman, 1998)."),
    ("model", "raf_desc_v6",
     "{b}RAF-DB{/b} ({n} test faces) - other real-world faces. The test faces are only for testing; the training faces fine-tuned v5, v4c, v6-arch and v6b. Official academic access, research use only; only numbers are shown, never RAF-DB pictures (Li, Deng & Du, CVPR 2017; Li & Deng, IEEE TIP 2019).",
     "{b}RAF-DB{/b} ({n} ڕووخساری تاقیکردنەوە) — ڕووخساری تری ژیانی ڕاستەقینە. ڕووخسارەکانی تاقیکردنەوە تەنها بۆ تاقیکردنەوەن؛ ڕووخسارەکانی ڕاهێنان v5، v4c، v6-arch و v6b یان ڕاهێنا. دەستگەیشتنی ئەکادیمیی فەرمی، تەنها بۆ توێژینەوە؛ تەنها ژمارە پیشان دەدرێت، هەرگیز وێنەی RAF-DB نا (Li, Deng & Du, CVPR 2017; Li & Deng, IEEE TIP 2019).",
     "{b}RAF-DB{/b} ({n} wajah ujian) — wajah dunia sebenar yang lain. Wajah ujian hanya untuk ujian; wajah latihan digunakan untuk melatih lanjut v5, v4c, v6-arch dan v6b. Akses akademik rasmi, untuk penyelidikan sahaja; hanya nombor ditunjukkan, tidak pernah gambar RAF-DB (Li, Deng & Du, CVPR 2017; Li & Deng, IEEE TIP 2019)."),
    ("model", "speed_mix_title", "Speed with v3 + v4b - previous live mix (laptop CPU, no graphics card)",
     "خێرایی لەگەڵ v3 + v4b - تێکەڵەی پێشوو (پرۆسێسەری لاپتۆپ، بێ کارتی گرافیک)",
     "Kelajuan dengan v3 + v4b - gabungan sebelum ini (CPU komputer riba, tanpa kad grafik)"),
    ("health", "agree", "v3 and its partner model agree", "v3 و مۆدێلە هاوبەشەکەی هاوڕان", "v3 dan model rakannya bersetuju"),
    ("health", "warn_disagree", "The two models (v3 and its partner model) often disagree: treat the emotions with care.",
     "دوو مۆدێلەکە (v3 و مۆدێلە هاوبەشەکەی) زۆرجار هاوڕا نین: بە وریاییەوە سەیری هەستەکان بکە.",
     "Kedua-dua model (v3 dan model rakannya) sering tidak bersetuju: lihat emosi dengan berhati-hati."),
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
    print(f"added {len(added)} texts ({len(T) - len(added)} were already there)")


if __name__ == "__main__":
    main()
