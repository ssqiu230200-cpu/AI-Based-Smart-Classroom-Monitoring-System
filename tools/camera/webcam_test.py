# ============================================================
# SMART CLASSROOM - Step 2 test: webcam -> face detection -> emotion
# Prints the emotions of all faces about once per second.
# Frames are only kept in memory and never saved.
#
# Run from the project folder:
#   python tools\camera\webcam_test.py                  (print only, stop with Ctrl+C)
#   python tools\camera\webcam_test.py --show           (also show a window, stop with q)
#   python tools\camera\webcam_test.py --detector haar  (compare with Haar Cascade)
# ============================================================

import argparse
import os
import sys
import time

import cv2

# Lets this script find config.py and core/ in the project folder
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from models.classifier import EmotionClassifier
from models.detector import FaceDetector

parser = argparse.ArgumentParser(description="Test face detection + emotion classification on the webcam.")
parser.add_argument("--camera", type=int, default=config.CAMERA_INDEX, help="camera number (0 = built-in)")
parser.add_argument("--detector", default=config.FACE_DETECTOR, choices=["yunet", "haar"])
parser.add_argument("--show", action="store_true", help="show the camera picture in a window")
args = parser.parse_args()

print("Loading model and face detector...")
detector = FaceDetector(args.detector)
classifier = EmotionClassifier()

camera = cv2.VideoCapture(args.camera)
if not camera.isOpened():
    print(f"Could not open camera {args.camera}. Check it's connected and not used by another app.")
    sys.exit(1)

print(f"Camera {args.camera} started, detector = {args.detector}. "
      f"Stop with {'q in the window' if args.show else 'Ctrl+C'}.")

last_print = 0
try:
    while True:
        ok, frame = camera.read()
        if not ok:
            print("Could not read a frame from the camera.")
            break

        start = time.perf_counter()
        faces = detector.detect(frame)
        detect_ms = (time.perf_counter() - start) * 1000

        start = time.perf_counter()
        probabilities = classifier.predict(frame, faces)
        classify_ms = (time.perf_counter() - start) * 1000

        results = [classifier.top_emotion(p) for p in probabilities]

        if time.time() - last_print >= 1:
            last_print = time.time()
            emotions = ", ".join(f"{emotion} {confidence:.0f}%" for emotion, confidence in results)
            print(f"{len(faces)} face(s): {emotions or '-'}   "
                  f"(detect {detect_ms:.0f} ms, classify {classify_ms:.0f} ms)")

        if args.show:
            for (x, y, w, h, _), (emotion, confidence) in zip(faces, results):
                cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 200, 0), 2)
                cv2.putText(frame, f"{emotion} {confidence:.0f}%", (x, max(y - 10, 20)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 200, 0), 2)
            cv2.imshow("Step 2 test - press q to quit", frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
        # The frame is simply overwritten by the next one - it is never written to disk
except KeyboardInterrupt:
    pass

camera.release()
cv2.destroyAllWindows()
print("Camera stopped.")
