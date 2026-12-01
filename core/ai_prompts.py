# ============================================================
# SMART CLASSROOM - Instructions for the online AI (Gemini or Claude)
# The AI only gets class NUMBERS and must choose its advice from core/tips.json.
# ============================================================

import json
import os

TIPS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tips.json")


def load_tips():
    """The classroom tips from core/tips.json (the teacher can edit that file)."""
    with open(TIPS_PATH, encoding="utf-8") as f:
        return json.load(f)["tips"]


# The teacher's dashboard language (languages plan, Step 5). Only this instruction changes -
# the data sent to the AI is still numbers only. The JSON keys and tip_ids stay English.
LANGUAGE_RULES = {
    "en": "Simple English",
    "ckb": "Answer in Central Kurdish (Sorani), Arabic script, simple words",
    "ms": "Answer in Bahasa Melayu",
}


def language_rule(lang):
    return LANGUAGE_RULES.get(lang, LANGUAGE_RULES["en"])


def suggestions_system_text(tips, lang="en"):
    """Instructions for live suggestions during an alert. The tip list is part of the
    instructions, so the AI can only choose tips from it."""
    tip_lines = "\n".join(f"- {t['id']}: {t['action']} (fits: {', '.join(t['fits'])})" for t in tips)
    return (
        "You help a lecturer during a live lesson. You get numbers only, about the whole class.\n"
        "Give exactly 3 practical classroom actions that take less than 5 minutes, "
        "chosen from the tip list below. Use each tip_id once. Do not choose tips in tips_already_tried.\n"
        "Adapt the wording of the action to the numbers, and explain why with the numbers.\n"
        "Be kind and supportive, never blame the teacher or the students.\n"
        "Never guess about one student, mental health or private life.\n"
        f"{language_rule(lang)}: each action max 12 words, each reason max 15 words.\n"
        'Answer only in JSON: [{"tip_id": "...", "action": "...", "why": "..."}, ...]\n\n'
        f"Tip list:\n{tip_lines}"
    )


def summary_system_text(lang="en"):
    """Instructions for the short lesson summary after Stop (core/lesson_summary.py)."""
    return (
        "You write a short summary of a finished lesson for the lecturer. You get numbers only, "
        "about the whole class (engagement %, alerts, when it dropped, tips tried and whether they helped).\n"
        "Write 2-3 short sentences about how the lesson went, using the numbers, and ONE practical idea "
        "for the next lesson.\n"
        "Be kind and supportive, never blame the teacher or the students. Never guess about one student, "
        "mental health or private life. Do not invent numbers.\n"
        f"{language_rule(lang)}: summary max 60 words, idea max 20 words.\n"
        'Answer only in JSON: {"summary": "...", "idea": "..."}'
    )


def weekly_system_text(lang="en"):
    """Instructions for the one kind sentence per class in the weekly report."""
    return (
        "You write ONE kind, supportive sentence about how a class went this week, for its lecturer. "
        "You get numbers only (lessons, average engagement %, change since last week, the lowest lesson, alerts, "
        "most common emotion).\n"
        "Mention one useful pattern from the numbers. Never blame the teacher or the students. "
        f"Do not invent numbers. {language_rule(lang)}, max 30 words.\n"
        'Answer only in JSON: {"sentence": "..."}'
    )
