# EARLY PROTOTYPE (archived in v1.3.0, not used by the dashboard): reads ONE photo, finds the faces with YuNet and
# prints/draws the emotion from my v2 CNN. Kept to show how the project started. Run from the project folder.
import cv2
import numpy as np
from tensorflow.keras.models import load_model

# ---- CHANGE THIS to your photo's filename ----
PHOTO_PATH = "test_photo.jpg"

model = load_model("models/emotion_model_v2_best.keras")

emotion_labels = ["angry", "disgust", "fear", "happy", "neutral", "sad", "surprise"]

engagement_map = {
    "happy": "High", "surprise": "High", "neutral": "Medium",
    "sad": "Low", "fear": "Low", "angry": "Low", "disgust": "Low",
}

engagement_colors = {
    "High": (0, 200, 0), "Medium": (0, 200, 200), "Low": (0, 0, 220),
}

frame = cv2.imread(PHOTO_PATH)
if frame is None:
    print(f"Could not find or open '{PHOTO_PATH}'.")
    exit()

(h, w) = frame.shape[:2]
gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

# Load YuNet - a modern, accurate, OpenCV-native face detector (ONNX-based)
face_detector = cv2.FaceDetectorYN_create(
    "models/face_detection_yunet.onnx",
    "",
    (w, h),
    score_threshold=0.6
)

_, detections = face_detector.detect(frame)

faces = []
if detections is not None:
    for det in detections:
        x, y, fw, fh = det[0:4].astype(int)
        det_confidence = det[14]
        x, y = max(0, x), max(0, y)
        fw = min(fw, w - x)
        fh = min(fh, h - y)
        if fw > 20 and fh > 20:
            faces.append((x, y, fw, fh, det_confidence))

print(f"Found {len(faces)} face(s) in the photo.")

if len(faces) > 0:
    face_number = 0
    for (x, y, fw, fh, det_confidence) in faces:
        face_number += 1
        face_roi = gray[y:y+fh, x:x+fw]
        if face_roi.size == 0:
            continue

        face_resized = cv2.resize(face_roi, (48, 48))
        face_normalized = face_resized / 255.0
        face_input = np.reshape(face_normalized, (1, 48, 48, 1))

        prediction = model.predict(face_input, verbose=0)[0]
        emotion_index = np.argmax(prediction)
        emotion = emotion_labels[emotion_index]
        emotion_confidence = prediction[emotion_index] * 100
        engagement = engagement_map[emotion]
        color = engagement_colors[engagement]

        print(f"Face {face_number} (detection confidence {det_confidence*100:.0f}%): "
              f"{emotion} ({emotion_confidence:.1f}%) -> Engagement: {engagement}")

        cv2.rectangle(frame, (x, y), (x+fw, y+fh), color, 3)
        label = f"F{face_number}: {emotion} {emotion_confidence:.0f}% | {engagement}"
        cv2.putText(frame, label, (x, max(y-10, 20)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)

    cv2.imshow("Emotion Detection Result - press any key to close", frame)
    cv2.waitKey(0)
    cv2.destroyAllWindows()
else:
    print("No face detected. Try a different, clearer photo.")
