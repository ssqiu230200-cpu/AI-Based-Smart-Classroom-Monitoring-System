# ============================================================
# SMART CLASSROOM - Step 4 test: run the engine without the dashboard
# Prints the class numbers once per second.
#
# Run from the project folder:
#   python tools\camera\engine_test.py --demo --show     (simulated class, no camera)
#   python tools\camera\engine_test.py --show            (real webcam)
#   python tools\camera\engine_test.py --demo --seconds 120
# Stop with Ctrl+C (or q in the window).
# ============================================================

import argparse
import os
import sys
import time

import cv2
import numpy as np

# Lets this script find config.py and core/ in the project folder
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

parser = argparse.ArgumentParser(description="Run the monitoring engine and print the numbers.")
parser.add_argument("--demo", action="store_true", help="simulated classroom (no camera, no model)")
parser.add_argument("--seconds", type=int, default=0, help="stop after this many seconds (0 = until Ctrl+C)")
parser.add_argument("--show", action="store_true", help="show the live picture in a window (memory only)")
args = parser.parse_args()

if args.demo:
    from core.demo import DemoEngine
    engine = DemoEngine()
else:
    print("Loading model and face detector...")
    from core.engine import CameraEngine
    engine = CameraEngine()

engine.start_session()
print(f"Session started ({engine.camera_name}). Stop with Ctrl+C.")
start = time.time()

try:
    while not args.seconds or time.time() - start < args.seconds:
        time.sleep(1)
        snap = engine.snapshot()
        s = snap["stats"]
        alert = snap["active_alert"]
        alert_text = (f"ALERT {alert['peak_low_pct']:.0f}% since {alert['started']}" if alert else "no alert")
        print(f"{time.time() - start:5.0f}s | students {s['total']:2} | engagement {s['engagement_pct']:3.0f}% "
              f"| low {s['low_share_pct']:3.0f}% (H{s['high']} M{s['medium']} L{s['low']}) "
              f"| {snap['camera']['fps']:4.1f} fps | {snap['latency_ms']:5.1f} ms | {alert_text}")

        if args.show:
            jpeg = engine.latest_jpeg()
            if jpeg:
                # Decoded from memory just to display it - never written to a file
                cv2.imshow("Engine test - press q to quit", cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR))
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
except KeyboardInterrupt:
    pass

engine.stop_session()
cv2.destroyAllWindows()

snap = engine.snapshot()
print(f"\nSession stopped. {len(snap['alerts'])} alert(s):")
for a in snap["alerts"]:
    print(f"  #{a['number']} {a['started']}-{a['ended']}  peak {a['peak_low_pct']}% "
          f"({a['not_participating']} of {a['total']})  {a['duration_s']} s  main emotion: {a['main_emotion']}")
print("Picture kept after stop:", engine.latest_jpeg() is not None)
