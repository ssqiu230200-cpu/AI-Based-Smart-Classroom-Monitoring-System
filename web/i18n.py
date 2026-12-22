# ============================================================
# SMART CLASSROOM - three languages: English, Kurdish Sorani, Bahasa Melayu
#
#   t("live.start_session")                      -> "Start session" / "دەستپێکردنی وانە" / "Mulakan sesi"
#   t("common.n_of_total", n=17, total=24)       -> "17 of 24"
#   t("live.session_stopped_press_start_session_to", ...)  {b}...{/b} -> bold
#
# - The texts come from translations/<lang>.json (built from the student's file by
#   tools/translations/build_translations.py) and are used exactly as written.
# - English is the default. A text that is missing in a language is shown in English -
#   never an empty label or a key name.
# - Values like {n}, {total}, {pct}, {tip}, {emotion} are filled in (and made safe for HTML).
#   {b}..{/b} = bold, {link}..{/link} = link (link="/url"), {code}..{/code} = file name.
# - The same texts go to the browser as window.I18N (see js_texts), so live updates,
#   the Coach, charts, pop-ups and alerts can be translated in JavaScript too.
# ============================================================

import json
import logging
import os
import re

from markupsafe import Markup, escape

import config

FOLDER = os.path.join(config.BASE_DIR, "translations")
DEFAULT = "en"
# Each language is written in its own language in the language menu
LANGUAGES = {
    "en": {"name": "English", "dir": "ltr"},
    "ckb": {"name": "کوردی", "dir": "rtl"},            # Central Kurdish (Sorani), Arabic script, right-to-left
    "ms": {"name": "Bahasa Melayu", "dir": "ltr"},
}
MARKERS = {"{b}": "<b>", "{/b}": "</b>", "{code}": "<code>", "{/code}": "</code>", "{/link}": "</a>"}
VALUE = re.compile(r"\{([a-z_]+)\}")
log = logging.getLogger(__name__)

_texts = {}                         # lang -> {key: text}
_by_english = {}                    # English text -> key (for texts the code already has in English)


def load(force=False):
    """Reads the language files once (again with force=True, e.g. after rebuilding them)."""
    if _texts and not force:
        return _texts
    _texts.clear()
    for lang in LANGUAGES:
        path = os.path.join(FOLDER, f"{lang}.json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                _texts[lang] = json.load(f)
        else:
            _texts[lang] = {}
    _by_english.clear()
    for key, text in _texts[DEFAULT].items():
        _by_english.setdefault(text, key)        # the first key wins if two pages share a text
    _exact.clear()                               # the message index is built again when needed
    return _texts


def normal_lang(lang):
    """'ckb' / 'ms' / 'en' - anything else becomes English."""
    return lang if lang in LANGUAGES else DEFAULT


def raw(key, lang=DEFAULT):
    """The text as written for this language, else English, else None."""
    texts = load()
    return texts.get(normal_lang(lang), {}).get(key) or texts[DEFAULT].get(key)


def fill(text, values, html=True):
    """Puts the values into {n}, {total}, ... (values that are not given stay as they are)."""
    def value(match):
        name = match.group(1)
        if name not in values:
            return match.group(0)
        return str(escape(values[name])) if html else str(values[name])
    return VALUE.sub(value, text)


def t(key, lang=DEFAULT, **values):
    """Translated text for the pages (safe HTML). Markers become bold / link / code."""
    text = raw(key, lang)
    if text is None:
        log.warning("Missing translation key: %s", key)
        text = values.pop("default", None) or key.split(".", 1)[-1].replace("_", " ").capitalize()
    link = values.pop("link", "#")
    new_tab = ' target="_blank" rel="noopener"' if values.pop("new_tab", False) else ""
    values.pop("default", None)
    # the translation itself is plain text ("'" may stay: attributes use double quotes)
    html = str(escape(text)).replace("&#39;", "'")
    for marker, tag in MARKERS.items():
        if marker == "{b}" and "{/b}" not in text:
            continue                             # {b} without {/b} is a value ("{a}% → {b}%"), not bold
        html = html.replace(marker, tag)
    html = html.replace("{link}", f'<a href="{escape(link)}"{new_tab}>')
    return Markup(fill(html, values))


def plain(key, lang=DEFAULT, **values):
    """The same text without markers, e.g. for CSV files, PDF and messages sent as JSON."""
    text = raw(key, lang)
    if text is None:
        log.warning("Missing translation key: %s", key)
        text = values.pop("default", None) or key
    for name in ("link", "new_tab", "default"):
        values.pop(name, None)
    return fill(_plain_text(text), values, html=False)


def key_for(english):
    """The key of a text that the code has in English (e.g. a tip from core/tips.json), or None."""
    load()
    return _by_english.get(english)


def translate_english(english, lang=DEFAULT, **values):
    """A text the code already has in English, in the chosen language (English if not translated)."""
    key = key_for(english)
    return plain(key, lang, **values) if key else fill(english, values, html=False)


# ---------------- messages the Python code makes in English ----------------
# The engine, Coach, advisor and lesson summary make their messages in English (one copy for every
# viewer, saved in the database as numbers + English). Just before a message is shown, translate()
# finds the matching sentence in the language files and puts the numbers back in:
#   "Engagement 38% ▼"  ->  pattern "Engagement {pct}%"  ->  "بەشداری 38% ▼"
# Text values ({tip}, {emotion}, {reason} ...) are translated too; number values are kept as they are.

TEXT_VALUES = {"tip", "emotion", "level", "time_of_day", "reason", "action", "name", "problem", "day", "part",
               "role", "grade", "camera", "file", "error", "mix", "label", "teacher", "code", "text",
               "res", "week", "date", "course"}
ANY_VALUES = {"value"}                       # anything the teacher typed (kept as it is, e.g. '99' or 'x')
NUMBER = r"[-+]?\d+(?:[.,]\d+)*"
CLOCK = r"\d{1,2}:\d{2}(?::\d{2})?"          # {time} = a clock time like 09:02
ARROWS = "▲▼→"
# Month and day names inside dates ("21 Oct 2026", "Mon 27 Oct") -> keys in the language files
DATE_WORDS = {w: f"date.{w.lower()}" for w in
              ("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec Mon Tue Wed Thu Fri Sat Sun".split())}
DATE_WORD = re.compile(r"\b(" + "|".join(DATE_WORDS) + r")\b")
COMMA = {"ckb": "، "}                # Kurdish writes its own comma

_exact = {}                         # lang -> {English text: translation}
_patterns = []                      # [(regex, text value names, {lang: translation})]
_cache = {}


def _plain_text(text):
    """Text without the bold / link / file-name markers ({b} alone is a value, e.g. '{a}% → {b}%')."""
    markers = r"\{/?(b|link|code)\}" if "{/b}" in text else r"\{/?(link|code)\}"
    return re.sub(markers, "", text)


def _compile(english):
    """'Engagement {pct}%' -> regex with one group per value (a repeated name must be the same value)."""
    parts, seen, last = [], set(), 0
    for match in VALUE.finditer(english):
        parts.append(re.escape(english[last:match.start()]))
        name = match.group(1)
        if name in seen:
            parts.append(f"(?P={name})")
        else:
            seen.add(name)
            kind = ".+?" if name in TEXT_VALUES | ANY_VALUES else CLOCK if name == "time" else NUMBER
            parts.append(f"(?P<{name}>{kind})")
        last = match.end()
    parts.append(re.escape(english[last:]))
    return re.compile("".join(parts)), seen & TEXT_VALUES


def _without_arrow(text):
    """'Last 10 min: {a}% → {b}% ▼' -> 'Last 10 min: {a}% → {b}%' (the arrow of the message is kept)."""
    return text[:-2] if len(text) > 2 and text[-1] in ARROWS and text[-2] == " " else text


def _add(english, translations):
    """One English sentence and its translations: an exact text, or a pattern if it has values."""
    english = _without_arrow(_plain_text(english))
    translations = {lang: _without_arrow(_plain_text(text)) for lang, text in translations.items()}
    if not VALUE.sub("", english).strip():
        return                                      # e.g. "{file}" alone: nothing to translate
    if VALUE.search(english):
        regex, text_names = _compile(english)
        _patterns.append((regex, text_names, translations, len(VALUE.sub("", english))))
    else:
        for lang, text in translations.items():
            _exact.setdefault(lang, {}).setdefault(english, text)


def _build_index():
    """Exact texts + patterns from every key. A sentence with ' · ' parts also adds each part
    (e.g. 'No faces in view yet · Check that the camera can see the class.' gives both halves)."""
    _exact.clear()
    _patterns.clear()
    _cache.clear()
    texts = _texts
    others = [lang for lang in LANGUAGES if lang != DEFAULT]
    for key, english in texts[DEFAULT].items():
        _add(english, {lang: texts[lang].get(key) or english for lang in others})
    for key, english in texts[DEFAULT].items():
        pieces = english.split(" · ")
        if len(pieces) < 2:
            continue
        for i, piece in enumerate(pieces):
            translations = {}
            for lang in others:
                split = (texts[lang].get(key) or english).split(" · ")
                translations[lang] = split[i] if len(split) == len(pieces) else piece
            _add(piece, translations)
    _patterns.sort(key=lambda p: -p[3])            # the most specific pattern first


def translate(text, lang=DEFAULT):
    """An English text made by the code, in the chosen language. English (or unknown text) stays as it is."""
    lang = normal_lang(lang)
    if lang == DEFAULT or not isinstance(text, str) or not text.strip():
        return text
    load()
    if not _exact:
        _build_index()
    if (lang, text) not in _cache:
        if len(_cache) > 20000:
            _cache.clear()
        _cache[(lang, text)] = _translate(text, lang)
    return _cache[(lang, text)]


def _translate(text, lang):
    exact = _exact.get(lang, {})
    if text in exact:
        return exact[text]
    if text.endswith(".") and text[:-1] in exact:             # "...was sent." / "...was sent"
        return exact[text[:-1]].rstrip(".") + "."
    if text.islower() and text.capitalize() in exact:          # "neutral" -> like "Neutral"
        found = exact[text.capitalize()]
        return found[:1].lower() + found[1:]
    for regex, text_names, translations, _ in _patterns:
        match = regex.fullmatch(text)
        if match and all(re.search(r"[^\W\d_]", match.group(n)) for n in text_names):
            values = {name: translate(value, lang) if name in text_names else value
                      for name, value in match.groupdict().items()}
            return fill(translations[lang], values, html=False)
    if len(text) > 2 and text[-1] in ARROWS and text[-2] == " ":
        inner = translate(text[:-2], lang)
        return f"{inner} {text[-1]}" if inner != text[:-2] else text
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z\"“])", text)
    if len(sentences) > 1:
        return " ".join(translate(s, lang) for s in sentences)
    if " · " in text:
        return " · ".join(translate(part, lang) for part in text.split(" · "))
    if ", " in text:
        parts = [translate(part, lang) for part in text.split(", ")]
        if parts != text.split(", "):                      # a list like "neutral 45%, happy 30%"
            return COMMA.get(lang, ", ").join(parts)
    if re.search(r"\d", text) and DATE_WORD.search(text):
        return DATE_WORD.sub(lambda m: raw(DATE_WORDS[m.group(1)], lang) or m.group(1), text)
    return text


# JSON fields that hold text for people (data fields like "level": "High" or "emotion": "sad"
# stay English, because the pages use them as names; the JavaScript translates those with T()).
TEXT_FIELDS = {"message", "title", "actions", "why", "headline", "action", "summary", "idea", "error", "sentence",
               "problem", "tip", "problems", "label", "name", "grade", "role", "date", "teacher", "class",
               "class_name", "session_start", "session_end",
               # Part 1 C: the F9 answer's sentences (core/f9_answer.py)
               "meaning", "change_text", "main_tip", "extra_tips", "reliability", "too_little_text",
               # Job 3: the AI Coach panel's tip texts and its "too little data" sentence (core/ai_coach.py)
               "text"}


def localize(data, lang, fields=TEXT_FIELDS, key=None):
    """A copy of JSON data with the text fields translated (used for every /api/ answer)."""
    if isinstance(data, dict):
        return {k: localize(v, lang, fields, k) for k, v in data.items()}
    if isinstance(data, list):
        return [localize(v, lang, fields, key) for v in data]
    if isinstance(data, str) and key in fields:
        return translate(data, lang)
    return data


def js_texts(lang):
    """All texts for the browser (window.I18N): English first, then the chosen language on top,
    so every key always has a text."""
    texts = load()
    merged = dict(texts[DEFAULT])
    merged.update({k: v for k, v in texts.get(normal_lang(lang), {}).items() if v})
    return merged


def text_dir(lang):
    return LANGUAGES[normal_lang(lang)]["dir"]


# ---------------- small helpers for the page design ----------------

def _as_plain(text):
    """t() gives safe HTML ('SETTINGS &amp; HELP'); turn it back into plain text before it is escaped
    again, otherwise the page would show '&amp;'."""
    return text.unescape() if isinstance(text, Markup) else str(text)


def title_html(text):
    """Page titles: first words bold, the rest normal ('<b>LIVE MONITOR</b> DASHBOARD').
    With '&' (Kurdish 'و', Malay 'dan') the part before it is bold ('<b>SETTINGS</b> & HELP')."""
    text = _as_plain(text)
    for joiner in (" & ", " و ", " dan "):
        if joiner in text:
            first, rest = text.split(joiner, 1)
            return Markup(f"<b>{escape(first)}</b>{escape(joiner)}{escape(rest)}")
    first, _, last = text.rpartition(" ")
    return Markup(f"<b>{escape(first)}</b> {escape(last)}" if first else f"<b>{escape(text)}</b>")


def bdi_ltr(text):
    """A code like '2026-W44' kept left-to-right inside Kurdish text (else it shows as 'W44-2026')."""
    return Markup(f'<bdi dir="ltr">{escape(text)}</bdi>')


def glow_html(text):
    """Login headline: the LAST word is gold ('... as it <span>happens.</span>', Job 5 design; in Kurdish and Malay
    the last word is also the verb, 'happens'). One word only -> nothing glows."""
    text = _as_plain(text)
    first, found, rest = text.rpartition(" ")
    if found and first:
        return Markup(f'{escape(first)} <span class="holo-text">{escape(rest)}</span>')
    return Markup(escape(text))
