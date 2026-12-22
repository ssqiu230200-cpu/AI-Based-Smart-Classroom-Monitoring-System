# ============================================================
# SMART CLASSROOM - build the language files from the student's translations
#
#   translations/dashboard_translations.json   (page, en, ckb, ms - written by the student)
#        -> translations/en.json, ckb.json, ms.json   ({short key: text})
#
# Keys are made from the page + the English words, e.g. "live.start_session".
# The texts are copied EXACTLY as written (never changed here).
# translations/extra_translations.json (texts the code needs that are not in the student's file)
# is added the same way, so native speakers can check those separately.
#
#   python tools\translations\build_translations.py
# ============================================================

import json
import os
import re
import sys

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FOLDER = os.path.join(PROJECT, "translations")
SOURCES = ["dashboard_translations.json", "extra_translations.json"]     # the second one is optional
LANGUAGES = ["en", "ckb", "ms"]
MAX_KEY_WORDS = 6


def slug(text):
    """'Start session' -> 'start_session', '{n} fps' -> 'n_fps'; markers like {b}...{/b} are dropped."""
    text = re.sub(r"\{/?(b|link|code)\}", " ", text.lower())
    words = re.findall(r"[a-z0-9]+", text)
    return "_".join(words[:MAX_KEY_WORDS]) or "text"


def build_keys(rows):
    """One key per row: page.slug, with _2, _3 ... when two texts of a page give the same slug."""
    used, keys = set(), []
    for row in rows:
        base = f"{row['page']}.{row.get('key') or slug(row['en'])}"
        key, number = base, 2
        while key in used:
            key, number = f"{base}_{number}", number + 1
        used.add(key)
        keys.append(key)
    return keys


def load_rows():
    rows = []
    for name in SOURCES:
        path = os.path.join(FOLDER, name)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for row in json.load(f):
                    rows.append({**row, "source": name})
    return rows


def main():
    rows = load_rows()
    keys = build_keys(rows)
    for lang in LANGUAGES:
        texts = {key: row[lang] for key, row in zip(keys, rows) if row.get(lang, "").strip()}
        with open(os.path.join(FOLDER, f"{lang}.json"), "w", encoding="utf-8") as f:
            json.dump(texts, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write("\n")
        print(f"{lang}.json: {len(texts)} texts")
    return keys


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
