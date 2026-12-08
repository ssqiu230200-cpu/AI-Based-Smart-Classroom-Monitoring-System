# EARLY PROTOTYPE (archived in v1.3.0, not used by the dashboard): the first live webcam test - Haar face
# detection + my first CNN, one emotion per face in an OpenCV window. The real system is core/engine.py.
import cv2
import numpy as np
import time
from tensorflow.keras.models import load_model

# Load our trained emotion model
model = load_model("models/emotion_model_best.keras")

# Load OpenCV's built-in face detector
face_cascade = cv2.CascadeClassifier(
    cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
)

emotion_labels = ["angry", "disgust", "fear", "happy", "neutral", "sad", "surprise"]

# Simple rule-based mapping: emotion -> engagement estimate
# This is an ESTIMATE based on facial expression, not a direct measurement of engagement
engagement_map = {
    "happy": "High",
    "surprise": "High",
    "neutral": "Medium",
    "sad": "Low",
    "fear": "Low",
    "angry": "Low",
    "disgust": "Low",
}

engagement_colors = {
    "High": (0, 200, 0),      # green
    "Medium": (0, 200, 200),  # yellow
    "Low": (0, 0, 220),       # red
}

# Only run the (expensive) CNN prediction every N frames, for speed
PREDICT_EVERY_N_FRAMES = 3
frame_count = 0

# Simple face tracking so predictions can be smoothed over time
tracked_faces = []
MAX_HISTORY = 5
MATCH_DISTANCE = 60


def get_center(x, y, w, h):
    return (x + w // 2, y + h // 2)


def match_or_create_track(center, box):
    for track in tracked_faces:
        tx, ty = track["center"]
        cx, cy = center
        distance = ((tx - cx) ** 2 + (ty - cy) ** 2) ** 0.5
        if distance < MATCH_DISTANCE:
            track["center"] = center
            track["box"] = box
            return track
    new_track = {"center": center, "box": box, "history": []}
    tracked_faces.append(new_track)
    return new_track


cap = cv2.VideoCapture(0)

if not cap.isOpened():
    print("Could not open webcam. Check it's connected and not used by another app.")
    exit()

print("Webcam started. Press 'q' to quit.")

prev_time = time.time()
fps = 0

while True:
    ret, frame = cap.read()
    if not ret:
        print("Failed to grab frame.")
        break

    frame_count += 1
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    faces = face_cascade.detectMultiScale(gray, scaleFactor=1.3, minNeighbors=5)

    current_centers = []

    for (x, y, w, h) in faces:
        center = get_center(x, y, w, h)
        current_centers.append(center)
        track = match_or_create_track(center, (x, y, w, h))

        if frame_count % PREDICT_EVERY_N_FRAMES == 0 or len(track["history"]) == 0:
            face_roi = gray[y:y+h, x:x+w]
            face_resized = cv2.resize(face_roi, (48, 48))
            face_normalized = face_resized / 255.0
            face_input = np.reshape(face_normalized, (1, 48, 48, 1))

            prediction = model.predict(face_input, verbose=0)[0]
            track["history"].append(prediction)
            if len(track["history"]) > MAX_HISTORY:
                track["history"].pop(0)

        if track["history"]:
            avg_prediction = np.mean(track["history"], axis=0)
            emotion_index = np.argmax(avg_prediction)
            emotion = emotion_labels[emotion_index]
            confidence = avg_prediction[emotion_index] * 100
            engagement = engagement_map[emotion]
            color = engagement_colors[engagement]

            cv2.rectangle(frame, (x, y), (x+w, y+h), color, 2)
            label = f"{emotion} {confidence:.0f}% | {engagement}"
            cv2.putText(frame, label, (x, y-10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)

    tracked_faces = [
        t for t in tracked_faces
        if any(((t["center"][0]-cx)**2 + (t["center"][1]-cy)**2)**0.5 < MATCH_DISTANCE
               for (cx, cy) in current_centers)
    ]

    curr_time = time.time()
    fps = 0.9 * fps + 0.1 * (1 / (curr_time - prev_time)) if curr_time != prev_time else fps
    prev_time = curr_time
    cv2.putText(frame, f"FPS: {fps:.1f}", (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    cv2.putText(frame, f"Faces detected: {len(faces)}", (10, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)

    cv2.imshow("Smart Classroom - Emotion Detection", frame)

    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()
print("Webcam stopped.")
