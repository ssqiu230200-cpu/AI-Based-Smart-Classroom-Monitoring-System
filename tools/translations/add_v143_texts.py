# ============================================================
# SMART CLASSROOM - texts of v1.4.3: Manage teachers (Edit, Delete, assign classes, clear messages) and the
# iPad / iPhone email fix on the Login page.
# Adds them to translations/extra_translations.json, then run tools\build_translations.py.
# The Kurdish and Malay texts are drafts: they must be CHECKED by a native speaker.
#   python tools\translations\add_v143_texts.py
# ============================================================

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from add_part1_texts import PATH          # noqa: E402  (same file, same format)

T = [
    # ---- Manage teachers page ----
    ("manage", "actions", "Actions", "کردارەکان", "Tindakan"),
    ("manage", "edit", "Edit", "دەستکاری", "Edit"),
    ("manage", "delete", "Delete", "سڕینەوە", "Padam"),
    ("manage", "remove", "Remove", "لابردن", "Buang"),
    ("manage", "assign", "Assign", "پێدان", "Tugaskan"),
    ("manage", "edit_account", "Edit account", "دەستکاریی هەژمار", "Edit akaun"),
    ("manage", "save_name_and_email", "Save name and email", "پاشەکەوتکردنی ناو و ئیمەیڵ", "Simpan nama dan e-mel"),
    ("manage", "assigned_classes", "Assigned classes", "پۆلە دیاریکراوەکان", "Kelas yang ditugaskan"),
    ("manage", "no_class_assigned_yet", "No class assigned yet. Assign an existing class or create a new one below.",
     "هێشتا هیچ پۆلێک دیاری نەکراوە. پۆلێکی هەبوو بدە یان لە خوارەوە پۆلێکی نوێ دروست بکە.",
     "Belum ada kelas ditugaskan. Tugaskan kelas sedia ada atau cipta kelas baharu di bawah."),
    ("manage", "edit_class", "Edit class", "دەستکاریی پۆل", "Edit kelas"),
    ("manage", "save_class", "Save class", "پاشەکەوتکردنی پۆل", "Simpan kelas"),
    ("manage", "assign_an_existing_class", "Assign an existing class", "پێدانی پۆلێکی هەبوو", "Tugaskan kelas sedia ada"),
    ("manage", "create_and_assign_a_new_class", "Create and assign a new class", "دروستکردن و پێدانی پۆلێکی نوێ",
     "Cipta dan tugaskan kelas baharu"),
    ("manage", "create_and_assign", "Create and assign", "دروستکردن و پێدان", "Cipta dan tugaskan"),
    ("manage", "every_class_is_assigned", "This teacher already has every class", "ئەم مامۆستایە هەموو پۆلەکانی هەیە",
     "Guru ini sudah mempunyai semua kelas"),
    ("manage", "classes_without_a_teacher", "Classes without a teacher (kept with their lessons)",
     "پۆلی بێ مامۆستا (لەگەڵ وانەکانیان هەڵگیراون)", "Kelas tanpa guru (disimpan bersama pelajarannya)"),
    ("manage", "class_exists_hint", "A class that already exists is not made twice: give it to more teachers with Edit → Assign.",
     "پۆلێک کە هەیە دووجار دروست ناکرێت: بە دەستکاری ← پێدان بیدە بە مامۆستای زیاتر.",
     "Kelas yang sudah wujud tidak dibuat dua kali: berikan kepada lebih ramai guru dengan Edit → Tugaskan."),
    ("manage", "confirm_delete_account", "Delete the account of {name}? They can no longer sign in. Their old lessons and reports are kept. This cannot be undone.",
     "هەژماری {name} بسڕدرێتەوە؟ چیتر ناتوانێت بچێتە ژوورەوە. وانە و ڕاپۆرتە کۆنەکانی هەڵدەگیرێن. ئەمە ناگەڕێتەوە.",
     "Padam akaun {name}? Mereka tidak lagi boleh log masuk. Pelajaran dan laporan lama disimpan. Ini tidak boleh dibatalkan."),
    ("manage", "confirm_remove_class", "Remove class {code} from this teacher? The class and its old lessons are kept.",
     "پۆلی {code} لەم مامۆستایە لاببرێت؟ پۆلەکە و وانە کۆنەکانی هەڵدەگیرێن.",
     "Buang kelas {code} daripada guru ini? Kelas dan pelajaran lamanya disimpan."),
    ("manage", "could_not_reach_the_dashboard", "The dashboard could not be reached. Check the Wi-Fi connection and try again - nothing was saved.",
     "داشبۆرد نەگەیشترا. پەیوەندیی وای-فای بپشکنە و دووبارە هەوڵ بدەرەوە - هیچ شتێک پاشەکەوت نەکرا.",
     "Papan pemuka tidak dapat dihubungi. Semak sambungan Wi-Fi dan cuba lagi - tiada apa-apa disimpan."),
    ("manage", "sign_in_again", "Your sign-in has ended. Please sign in again - nothing was saved.",
     "چوونەژوورەوەکەت کۆتایی هات. تکایە دووبارە بچۆ ژوورەوە - هیچ شتێک پاشەکەوت نەکرا.",
     "Log masuk anda telah tamat. Sila log masuk semula - tiada apa-apa disimpan."),
    ("manage", "the_dashboard_answered_error", "The dashboard answered with error {code}. Nothing was saved - please try again.",
     "داشبۆرد بە هەڵەی {code} وەڵامی دایەوە. هیچ شتێک پاشەکەوت نەکرا - تکایە دووبارە هەوڵ بدەرەوە.",
     "Papan pemuka menjawab dengan ralat {code}. Tiada apa-apa disimpan - sila cuba lagi."),
    # ---- Login page / email fields on iPad and iPhone ----
    ("login", "email_other_keyboard", "This email contains a character that is not allowed: {text}. Switch the keyboard to English and type it again.",
     "ئەم ئیمەیڵە پیتێکی تێدایە کە ڕێگەپێدراو نییە: {text}. کیبۆرد بگۆڕە بۆ ئینگلیزی و دووبارە بینووسەوە.",
     "E-mel ini mengandungi aksara yang tidak dibenarkan: {text}. Tukar papan kekunci kepada bahasa Inggeris dan taip semula."),
    ("login", "email_format", "Check the email: it needs one @ and a domain, for example name@university.edu.",
     "ئیمەیڵەکە بپشکنە: پێویستی بە یەک @ و دۆمەینێک هەیە، بۆ نموونە name@university.edu.",
     "Semak e-mel: ia memerlukan satu @ dan domain, contohnya name@university.edu."),
    # ---- messages made by app.py (translated just before they are shown) ----
    ("messages", "signed_out", "Your sign-in has ended. Please sign in again - nothing was saved.",
     "چوونەژوورەوەکەت کۆتایی هات. تکایە دووبارە بچۆ ژوورەوە - هیچ شتێک پاشەکەوت نەکرا.",
     "Log masuk anda telah tamat. Sila log masuk semula - tiada apa-apa disimpan."),
    ("messages", "bad_email", "This is not a valid email address. Type it with English letters and numbers (for example name@university.edu) and try again.",
     "ئەمە ناونیشانێکی ئیمەیڵی دروست نییە. بە پیت و ژمارەی ئینگلیزی بینووسە (بۆ نموونە name@university.edu) و دووبارە هەوڵ بدەرەوە.",
     "Ini bukan alamat e-mel yang sah. Taip dengan huruf dan nombor Inggeris (contohnya name@university.edu) dan cuba lagi."),
    ("messages", "class_exists_assign", "Class {course} already exists. Use Edit → Assign to give it to {name}.",
     "پۆلی {course} پێشتر هەیە. دەستکاری ← پێدان بەکاربهێنە بۆ پێدانی بە {name}.",
     "Kelas {course} sudah wujud. Gunakan Edit → Tugaskan untuk memberikannya kepada {name}."),
    ("messages", "class_gone", "This class does not exist any more.", "ئەم پۆلە چیتر بوونی نییە.", "Kelas ini tidak wujud lagi."),
    ("messages", "enter_course_code_and_name", "Enter a course code and name.", "کۆد و ناوی کۆرس بنووسە.",
     "Masukkan kod dan nama kursus."),
    ("messages", "class_code_used", "Another class already uses the code {course}.", "پۆلێکی تر پێشتر کۆدی {course} بەکاردەهێنێت.",
     "Kelas lain sudah menggunakan kod {course}."),
    ("messages", "class_saved", "Class {course} saved.", "پۆلی {course} پاشەکەوت کرا.", "Kelas {course} disimpan."),
    ("messages", "choose_teacher_and_class", "Choose a teacher and one of the classes.", "مامۆستایەک و یەکێک لە پۆلەکان هەڵبژێرە.",
     "Pilih seorang guru dan salah satu kelas."),
    ("messages", "class_assigned", "Class {course} assigned to {name}.", "پۆلی {course} درا بە {name}.",
     "Kelas {course} ditugaskan kepada {name}."),
    ("messages", "teaching_class_now", "{name} is teaching {course} right now. Remove the class after the lesson.",
     "{name} ئێستا {course} دەڵێتەوە. دوای وانەکە پۆلەکە لاببە.",
     "{name} sedang mengajar {course} sekarang. Buang kelas selepas pelajaran."),
    ("messages", "class_removed", "Class {course} removed from {name}. The class and its old lessons are kept.",
     "پۆلی {course} لە {name} لابرا. پۆلەکە و وانە کۆنەکانی هەڵگیراون.",
     "Kelas {course} dibuang daripada {name}. Kelas dan pelajaran lamanya disimpan."),
    ("messages", "only_teacher_viewer_edit", "Only Teacher and Viewer accounts can be edited here.",
     "تەنها هەژماری مامۆستا و بینەر لێرە دەستکاری دەکرێن.", "Hanya akaun Guru dan Pemerhati boleh diedit di sini."),
    ("messages", "account_saved", "{name} saved.", "{name} پاشەکەوت کرا.", "{name} disimpan."),
    ("messages", "account_gone", "This account does not exist any more.", "ئەم هەژمارە چیتر بوونی نییە.",
     "Akaun ini tidak wujud lagi."),
    ("messages", "admin_not_deleted", "Administrator accounts cannot be deleted.", "هەژماری بەڕێوەبەر ناسڕدرێتەوە.",
     "Akaun Pentadbir tidak boleh dipadam."),
    ("messages", "teaching_now_delete_later", "{name} is teaching a lesson right now. Delete the account after the lesson.",
     "{name} ئێستا وانە دەڵێتەوە. دوای وانەکە هەژمارەکە بسڕەوە.",
     "{name} sedang mengajar sekarang. Padam akaun selepas pelajaran."),
    ("messages", "teacher_other_device", "On another device you can open your dashboard, classes and reports. Start, stop and the camera work only on the laptop that runs the dashboard.",
     "لەسەر ئامێرێکی تر دەتوانیت داشبۆرد و پۆل و ڕاپۆرتەکانت بکەیتەوە. دەستپێکردن و وەستاندن و کامێرا تەنها لەسەر ئەو لاپتۆپە کار دەکەن کە داشبۆردەکەی تێدا کار دەکات.",
     "Pada peranti lain anda boleh membuka papan pemuka, kelas dan laporan anda. Mula, henti dan kamera hanya berfungsi pada komputer riba yang menjalankan papan pemuka."),
    ("messages", "account_deleted", "{name}'s account was deleted. Old lessons and reports are kept.",
     "هەژماری {name} سڕایەوە. وانە و ڕاپۆرتە کۆنەکان هەڵگیراون.",
     "Akaun {name} telah dipadam. Pelajaran dan laporan lama disimpan."),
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
