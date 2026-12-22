# ============================================================
# SMART CLASSROOM - one test call to the online AI (Gemini or Claude)
# Sends made-up class NUMBERS (no images, no names) and prints the 3 suggestions.
# The API key is never printed.
#
#   python tools\evaluation\ai_test_call.py          (English)
#   python tools\evaluation\ai_test_call.py ckb      (Kurdish Sorani)   /   ms   (Bahasa Melayu)
# ============================================================

import os
import sys
import time

# Lets this script find config.py and core/ in the project folder
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from core.ai_assistant import get_suggestions, provider_status

EXAMPLE_NUMBERS = {
    "minute_of_lesson": 35, "lesson_length_min": 60, "time_of_day": "14:20",
    "students_detected": 18, "engagement_pct": 42, "low_share_pct": 39,
    "low_for_seconds": 150, "trend_last_5_min": "falling",
    "top_emotions": {"neutral": 45, "sad": 25, "happy": 15},
    "alerts_this_lesson": 2, "tips_already_tried": ["quick question"],
}

sys.stdout.reconfigure(encoding="utf-8")         # Kurdish letters in the Windows console
status = provider_status()
print(f"Provider: {status['provider']}  model: {status.get('model', '-')}")
print(f"Package installed: {status.get('package_installed')}  key set in .env: {status.get('key_set')}")
if not status["ready"]:
    print(f"Not ready: {status['reason']}")
    print("The dashboard will use the rule-based advisor until this is fixed.")
    sys.exit(1)

lang = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in ("en", "ckb", "ms") else "en"
start = time.time()
suggestions = get_suggestions(EXAMPLE_NUMBERS, lang=lang)
print(f"Answer ({lang}) after {time.time() - start:.1f} s:")
if suggestions:
    for number, s in enumerate(suggestions, start=1):
        print(f"  {number}. {s['action']}  ({s['why']})")
else:
    print("  No valid suggestions (no connection, wrong key, timeout or wrong format)")
    print("  -> the dashboard would use the rule-based advice.")
