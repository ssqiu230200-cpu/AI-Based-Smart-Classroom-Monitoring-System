# ============================================================
# Regression test: every {value} in the language files can really be filled in.
# The page (common.js i18nFill) and web/i18n.py only fill names made of a-z and "_". A name with a digit such as
# {k3} was never filled, so the Evaluation page showed "3 levels {k3}" instead of the observers' kappa values.
#   python -m unittest tests.test_translation_placeholders
# ============================================================

import json
import os
import re
import unittest

from web import i18n
from web import observer_eval

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANGUAGES = ("en", "ckb", "ms")
ANY_BRACE = re.compile(r"\{([^{}]*)\}")
MARKUP = re.compile(r"/?(b|code|link)")                 # {b}...{/b}, {code}...{/code}, {link}...{/link}


def texts(lang):
    with open(os.path.join(ROOT, "translations", f"{lang}.json"), encoding="utf-8") as f:
        return json.load(f)


class PlaceholderNames(unittest.TestCase):
    def test_every_placeholder_can_be_filled(self):
        for lang in LANGUAGES:
            for key, text in texts(lang).items():
                for name in ANY_BRACE.findall(text if isinstance(text, str) else ""):
                    with self.subTest(lang=lang, key=key, name=name):
                        self.assertTrue(i18n.VALUE.fullmatch("{" + name + "}") or MARKUP.fullmatch(name),
                                        f"{{{name}}} in {key} can never be filled (only a-z and _ allowed)")

    def test_same_placeholders_in_all_three_languages(self):
        en = texts("en")
        for lang in ("ckb", "ms"):
            other = texts(lang)
            for key, text in en.items():
                if isinstance(text, str):
                    with self.subTest(lang=lang, key=key):
                        self.assertEqual(sorted(set(i18n.VALUE.findall(text))),
                                         sorted(set(i18n.VALUE.findall(other.get(key, "")))))


class ObserverAgreementLine(unittest.TestCase):
    """The Evaluation page line 'Observer agreement (Cohen's kappa)' shows the real kappa values."""

    def test_page_sends_exactly_the_names_the_text_uses(self):
        with open(os.path.join(ROOT, "web", "static", "js", "evaluation.js"), encoding="utf-8") as f:
            js = f.read()
        call = re.search(r'T\("obs\.agreement",\s*\{([^}]*)\}', js).group(1)
        sent = set(re.findall(r"([a-z_]+)\s*:", call))
        for lang in LANGUAGES:
            wanted = set(i18n.VALUE.findall(texts(lang)["obs.agreement"]))
            self.assertEqual(wanted, sent, lang)

    def test_real_kappa_values_are_filled_in(self):
        # two observers, four students: the values come from the real calculation (web/observer_eval.py)
        pairs = [("High", "High"), ("Medium", "Medium"), ("Low", "Low"), ("High", "Medium"), ("Low", "High")]
        rows = [{"session_id": 1, "round": 1, "anon_id": f"S0{i}", "observer": obs, "rating": rating, "time": i,
                 "system_emotion_only": None, "system_multi_cue": None}
                for i, pair in enumerate(pairs) for obs, rating in zip(("O1", "O2"), pair)]
        agreement = observer_eval.evaluate(rows)["agreement"]
        self.assertEqual(agreement["n"], 5)
        values = {"n": agreement["n"], "kappa_three": agreement["kappa_three"],
                  "kappa_two": agreement["kappa_two"], "pct": agreement["same_level_pct"]}
        for lang in LANGUAGES:
            line = i18n.fill(texts(lang)["obs.agreement"], values, html=False)
            self.assertNotIn("{", line, lang)
            self.assertIn(str(agreement["kappa_three"]), line)
            self.assertIn(str(agreement["kappa_two"]), line)


if __name__ == "__main__":
    unittest.main()
