# ============================================================
# SMART CLASSROOM - CNN V3
# Improves the V2 model (weakest emotions: fear and sad) by training it further
# with a better recipe. V2 is only READ - it is never changed.
#
#   python train_model_v3.py        (about 2 hours on a 4-core laptop)
#
# What is different from train_model_v2.py:
#   1. Starts from the trained V2 weights instead of from zero (fine-tuning)
#   2. Brightness changes in the augmentation (classrooms have different light)
#   3. Softer class weights: square root of "balanced", so the tiny disgust class
#      does not take too much attention away from fear and sad
#   4. Learning rate that slowly goes down (cosine schedule) for careful small steps
#   5. Saves training history, test report and confusion matrix in results/model_v3/
# The best model is chosen on the VALIDATION images; the TEST images are only used at the end.
# ============================================================

import os

import matplotlib
matplotlib.use("Agg")   # save the chart to a file, no window
import matplotlib.pyplot as plt
import numpy as np
import tensorflow as tf
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.utils.class_weight import compute_class_weight
from tensorflow.keras.callbacks import CSVLogger, EarlyStopping, ModelCheckpoint
from tensorflow.keras.models import load_model
from tensorflow.keras.preprocessing.image import ImageDataGenerator

START_MODEL = "models/emotion_model_v2_best.keras"     # read only
NEW_MODEL = "models/emotion_model_v3_best.keras"
RESULTS_DIR = os.path.join("results", "model_v3")
EPOCHS = 30
BATCH_SIZE = 64
os.makedirs(RESULTS_DIR, exist_ok=True)


# ============================================================
# Part 1: Data (same folders and same 10% validation split as V2)
# ============================================================

train_datagen = ImageDataGenerator(
    rescale=1.0 / 255,
    rotation_range=15,
    width_shift_range=0.10,
    height_shift_range=0.10,
    zoom_range=0.15,
    brightness_range=(0.7, 1.3),     # NEW: darker / brighter faces
    horizontal_flip=True,
    fill_mode="nearest",
    validation_split=0.10,
)
plain_datagen = ImageDataGenerator(rescale=1.0 / 255, validation_split=0.10)

common = dict(target_size=(48, 48), color_mode="grayscale", batch_size=BATCH_SIZE, class_mode="categorical")
train_generator = train_datagen.flow_from_directory("dataset/FER2013/train", subset="training", shuffle=True, **common)
validation_generator = plain_datagen.flow_from_directory("dataset/FER2013/train", subset="validation", shuffle=False, **common)
test_generator = ImageDataGenerator(rescale=1.0 / 255).flow_from_directory("dataset/FER2013/test", shuffle=False, **common)

labels = list(train_generator.class_indices.keys())
print("Classes:", labels)


# ============================================================
# Part 2: Softer class weights (square root of balanced weights)
# ============================================================

classes = np.unique(train_generator.classes)
balanced = compute_class_weight(class_weight="balanced", classes=classes, y=train_generator.classes)
class_weights = dict(zip(classes, np.sqrt(balanced)))
print("Class weights:", {labels[c]: round(float(w), 2) for c, w in class_weights.items()})


# ============================================================
# Part 3: Start from the V2 model, new optimizer with a slowly falling learning rate
# ============================================================

model = load_model(START_MODEL, compile=False)
steps = len(train_generator) * EPOCHS
learning_rate = tf.keras.optimizers.schedules.CosineDecay(initial_learning_rate=3e-4, decay_steps=steps, alpha=0.01)
model.compile(
    optimizer=tf.keras.optimizers.Adam(learning_rate=learning_rate),
    loss=tf.keras.losses.CategoricalCrossentropy(label_smoothing=0.1),
    metrics=["accuracy"],
)

# How good is V2 on the validation images before we start? V3 must beat this.
start_loss, start_accuracy = model.evaluate(validation_generator, verbose=0)
print(f"V2 validation accuracy before fine-tuning: {start_accuracy:.4f}")


# ============================================================
# Part 4: Train - keep only the best version (by validation accuracy)
# ============================================================

checkpoint = ModelCheckpoint(NEW_MODEL, monitor="val_accuracy", mode="max", save_best_only=True,
                             initial_value_threshold=start_accuracy, verbose=1)
early_stop = EarlyStopping(monitor="val_accuracy", mode="max", patience=8, restore_best_weights=True, verbose=1)
history_log = CSVLogger(os.path.join(RESULTS_DIR, "training_history.csv"))

model.fit(
    train_generator,
    validation_data=validation_generator,
    epochs=EPOCHS,
    class_weight=class_weights,
    callbacks=[checkpoint, early_stop, history_log],
    verbose=2,          # one line per epoch
)

if not os.path.exists(NEW_MODEL):
    print("V3 never beat V2 on the validation images - keep using V2. Nothing saved.")
    raise SystemExit


# ============================================================
# Part 5: Final test on the TEST images (never used during training)
# ============================================================

best = load_model(NEW_MODEL, compile=False)
true_classes = test_generator.classes


def predict(model, generator, mirror=False):
    generator.reset()
    images = np.concatenate([generator[i][0] for i in range(len(generator))])
    if mirror:
        images = images[:, :, ::-1, :]
    return model.predict(images, batch_size=256, verbose=0)


normal = predict(best, test_generator)
both = (normal + predict(best, test_generator, mirror=True)) / 2      # normal + mirrored face averaged

lines = []
for name, probabilities in [("V3", normal), ("V3 + mirror averaging", both)]:
    predicted = np.argmax(probabilities, axis=1)
    accuracy = float(np.mean(predicted == true_classes))
    report = classification_report(true_classes, predicted, target_names=labels, digits=2)
    lines += [f"===== {name} =====", f"Test accuracy: {accuracy:.4f}", "", report, ""]
    print(lines[-4], "\n", report)

with open(os.path.join(RESULTS_DIR, "evaluation_report_v3.txt"), "w") as f:
    f.write("\n".join(lines))

# Confusion matrix (with mirror averaging, as used in the live system)
cm = confusion_matrix(true_classes, np.argmax(both, axis=1))
plt.figure(figsize=(8, 6))
plt.imshow(cm, cmap="Blues")
plt.title("Confusion Matrix - Emotion Detection (V3 Model)")
plt.colorbar()
plt.xticks(range(len(labels)), labels, rotation=45)
plt.yticks(range(len(labels)), labels)
for i in range(cm.shape[0]):
    for j in range(cm.shape[1]):
        plt.text(j, i, cm[i, j], ha="center", va="center", color="white" if cm[i, j] > cm.max() / 2 else "black")
plt.ylabel("True Emotion")
plt.xlabel("Predicted Emotion")
plt.tight_layout()
plt.savefig(os.path.join(RESULTS_DIR, "confusion_matrix_v3.png"))

print(f"\nDone. Model: {NEW_MODEL}. Reports in {RESULTS_DIR}/")
