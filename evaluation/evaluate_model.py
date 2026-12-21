# Training history: evaluates my v2 CNN on the FER2013 test set - classification report + confusion matrix
# (evaluation/evaluation_report_v2.txt, evaluation/confusion_matrix_v2.png). Run from the project folder.
import numpy as np
from tensorflow.keras.models import load_model
from tensorflow.keras.preprocessing.image import ImageDataGenerator
from sklearn.metrics import classification_report, confusion_matrix
import matplotlib.pyplot as plt

# Load our IMPROVED trained model (v2)
model = load_model("models/emotion_model_v2_best.keras")

# Load the test set (same as training - normalized, NOT augmented, NOT shuffled)
test_dir = "dataset/FER2013/test"
test_datagen = ImageDataGenerator(rescale=1./255)

test_generator = test_datagen.flow_from_directory(
    test_dir,
    target_size=(48, 48),
    color_mode="grayscale",
    batch_size=64,
    class_mode="categorical",
    shuffle=False  # important: keep order so predictions line up with true labels
)

emotion_labels = list(test_generator.class_indices.keys())
print("Classes:", emotion_labels)

# Step 1: Overall accuracy
test_loss, test_accuracy = model.evaluate(test_generator)
print(f"\nOverall Test Accuracy: {test_accuracy:.4f}")
print(f"Overall Test Loss: {test_loss:.4f}")

# Step 2: Get predictions for every test image
print("\nRunning predictions on the full test set...")
predictions = model.predict(test_generator, verbose=1)
predicted_classes = np.argmax(predictions, axis=1)
true_classes = test_generator.classes  # the real/actual labels

# Step 3: Precision, Recall, F1-score (per class + overall averages)
print("\n--- Classification Report (Precision / Recall / F1) ---")
report = classification_report(true_classes, predicted_classes, target_names=emotion_labels)
print(report)

# Save the report to a text file too, so you can paste it into your thesis
with open("evaluation/evaluation_report_v2.txt", "w") as f:
    f.write(f"Overall Test Accuracy: {test_accuracy:.4f}\n")
    f.write(f"Overall Test Loss: {test_loss:.4f}\n\n")
    f.write(report)
print("\nSaved full report to evaluation_report_v2.txt")

# Step 4: Confusion Matrix
cm = confusion_matrix(true_classes, predicted_classes)

plt.figure(figsize=(8, 6))
plt.imshow(cm, interpolation='nearest', cmap='Blues')
plt.title("Confusion Matrix - Emotion Detection (V2 Model)")
plt.colorbar()
tick_marks = np.arange(len(emotion_labels))
plt.xticks(tick_marks, emotion_labels, rotation=45)
plt.yticks(tick_marks, emotion_labels)

thresh = cm.max() / 2.0
for i in range(cm.shape[0]):
    for j in range(cm.shape[1]):
        plt.text(j, i, format(cm[i, j], 'd'),
                 ha="center", va="center",
                 color="white" if cm[i, j] > thresh else "black")

plt.ylabel('True Emotion')
plt.xlabel('Predicted Emotion')
plt.tight_layout()
plt.savefig("evaluation/confusion_matrix_v2.png")
print("Saved confusion matrix image to confusion_matrix_v2.png")

plt.show()