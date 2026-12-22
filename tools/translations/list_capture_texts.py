# ============================================================
# SMART CLASSROOM - Critical emotion capture: list of all its texts (Step 8)
#
# Writes results/capture_translations.md: every text of the capture feature in English, Kurdish
# (Sorani) and Malay, marked "given" (written by the student - used exactly) or "translated"
# (translated the same way by Claude - please let a native speaker check these).
#
#   python tools\translations\list_capture_texts.py
# ============================================================

import json
import os
import sys

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SOURCE = os.path.join(PROJECT, "translations", "extra_translations.json")
OUTPUT = os.path.join(PROJECT, "results", "capture_translations.md")

# Texts of the feature outside the "capture" page group
OTHER_KEYS = {("notice", "photos_of_critical_moments_kept")} | {("messages", key) for key in (
    "capture_settings_saved", "capture_settings_out_of_range", "choose_critical_or_normal", "always_normal",
    "audit_log_ok", "audit_log_changed", "enter_password_again_msg", "answer_yes_or_no", "already_reviewed",
    "review_saved", "photo_already_deleted", "photo_deleted_msg", "too_many_wrong_passwords_wait",
    "wrong_password_try_again", "alert_rejected_by_lecturer")}

# The English texts the student gave with their translations (prompt Steps 3, 7 and 8)
GIVEN = {
    "Critical emotion capture", "Critical", "Normal", "Review captures", "{n} to review", "Yes, correct",
    "No, wrong", "Delete now", "Deleted in {n} days", "Pending", "Accepted", "Rejected", "Expired",
    "Accepted cases (last 7 days)", "Lecturer-confirmed precision",
    "For student support and feedback only — not for marks or discipline.",
    "Photos of critical moments are kept for lecturer review for up to 7 days, then deleted.",
    "Only short face photos of critical moments are kept, encrypted, for lecturer review, and deleted after 7 days "
    "at the latest. Rejected photos are deleted at once. The system never recognises who a student is.",
}


def capture_rows():
    with open(SOURCE, encoding="utf-8") as f:
        rows = json.load(f)
    return [r for r in rows if r["page"] == "capture" or (r["page"], r.get("key")) in OTHER_KEYS]


def cell(text):
    return text.replace("|", "\\|").replace("\n", " ")


def main():
    rows = capture_rows()
    given = [r for r in rows if r["en"] in GIVEN]
    lines = ["# Critical emotion capture - texts in three languages", "",
             "Made by `python tools\\translations\\list_capture_texts.py` from `translations/extra_translations.json`.", "",
             f"**{len(rows)} texts**: {len(given)} given by me (used exactly as written) and "
             f"{len(rows) - len(given)} translated the same way by Claude - **please let a native Kurdish and "
             "Malay speaker check the translated ones** (column *Source*).", "",
             "Kurdish pages stay right-to-left. `{n}`, `{b}...{/b}`, `{code}...{/code}` are filled in by the "
             "dashboard (numbers, bold, code) - keep them as they are.", "",
             "| # | Key | English | کوردی (ckb) | Bahasa Melayu (ms) | Source |",
             "|---|---|---|---|---|---|"]
    for number, r in enumerate(rows, 1):
        source = "given" if r["en"] in GIVEN else "translated"
        lines.append(f"| {number} | `{r['page']}.{r.get('key', '')}` | {cell(r['en'])} | {cell(r['ckb'])} | "
                     f"{cell(r['ms'])} | {source} |")
    lines += ["", "## Note for the native-speaker check", "",
              "- *Normal* (your text: ئاسایی) is the same Kurdish word the dashboard already uses for the emotion "
              "*Neutral*, so the AI Model page shows \"ئاسایی ← ئاسایی\" (Neutral → Normal). Kept exactly as you "
              "wrote it - change one of them if you prefer.", ""]
    os.makedirs(os.path.dirname(OUTPUT), exist_ok=True)
    with open(OUTPUT, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"{len(rows)} texts ({len(given)} given, {len(rows) - len(given)} translated) -> {OUTPUT}")
    return rows


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
