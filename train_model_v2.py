# ============================================================
# SMART CLASSROOM - CNN V3
# Stronger + faster emotion recognition model
# ============================================================

# Part 1: Import tools
import tensorflow as tf
import numpy as np

from tensorflow.keras.preprocessing.image import ImageDataGenerator
from tensorflow.keras.callbacks import (
    ModelCheckpoint,
    EarlyStopping,
    ReduceLROnPlateau
)
from sklearn.utils.class_weight import compute_class_weight


# ============================================================
# Part 2: Dataset locations
# ============================================================

train_dir = "dataset/FER2013/train"
test_dir = "dataset/FER2013/test"


# ============================================================
# Part 3: Prepare the training data
# ============================================================

train_datagen = ImageDataGenerator(
    rescale=1.0 / 255,
    rotation_range=15,
    width_shift_range=0.10,
    height_shift_range=0.10,
    zoom_range=0.15,
    horizontal_flip=True,
    fill_mode="nearest",
    validation_split=0.10
)

validation_datagen = ImageDataGenerator(
    rescale=1.0 / 255,
    validation_split=0.10
)

test_datagen = ImageDataGenerator(
    rescale=1.0 / 255
)


# ============================================================
# Training generator
# ============================================================

train_generator = train_datagen.flow_from_directory(
    train_dir,
    target_size=(48, 48),
    color_mode="grayscale",
    batch_size=64,
    class_mode="categorical",
    subset="training",
    shuffle=True
)


# ============================================================
# Validation generator
# ============================================================

validation_generator = validation_datagen.flow_from_directory(
    train_dir,
    target_size=(48, 48),
    color_mode="grayscale",
    batch_size=64,
    class_mode="categorical",
    subset="validation",
    shuffle=False
)


# ============================================================
# Test generator
# ============================================================

test_generator = test_datagen.flow_from_directory(
    test_dir,
    target_size=(48, 48),
    color_mode="grayscale",
    batch_size=64,
    class_mode="categorical",
    shuffle=False
)


print("\nClasses found:")
print(train_generator.class_indices)


# ============================================================
# Part 3b: Class weights
# ============================================================

classes = np.unique(train_generator.classes)

class_weights_array = compute_class_weight(
    class_weight="balanced",
    classes=classes,
    y=train_generator.classes
)

class_weights = dict(
    zip(classes, class_weights_array)
)

print("\nClass weights:")
print(class_weights)


# ============================================================
# Part 4: Build V3 CNN
# ============================================================

model = tf.keras.Sequential([

    # Block 1
    tf.keras.layers.Conv2D(32, (3, 3), padding="same", activation="relu", input_shape=(48, 48, 1)),
    tf.keras.layers.BatchNormalization(),
    tf.keras.layers.Conv2D(32, (3, 3), padding="same", activation="relu"),
    tf.keras.layers.BatchNormalization(),
    tf.keras.layers.MaxPooling2D(pool_size=(2, 2)),
    tf.keras.layers.Dropout(0.20),

    # Block 2
    tf.keras.layers.Conv2D(64, (3, 3), padding="same", activation="relu"),
    tf.keras.layers.BatchNormalization(),
    tf.keras.layers.Conv2D(64, (3, 3), padding="same", activation="relu"),
    tf.keras.layers.BatchNormalization(),
    tf.keras.layers.MaxPooling2D(pool_size=(2, 2)),
    tf.keras.layers.Dropout(0.25),

    # Block 3
    tf.keras.layers.Conv2D(128, (3, 3), padding="same", activation="relu"),
    tf.keras.layers.BatchNormalization(),
    tf.keras.layers.Conv2D(128, (3, 3), padding="same", activation="relu"),
    tf.keras.layers.BatchNormalization(),
    tf.keras.layers.MaxPooling2D(pool_size=(2, 2)),
    tf.keras.layers.Dropout(0.30),

    # Block 4
    tf.keras.layers.Conv2D(256, (3, 3), padding="same", activation="relu"),
    tf.keras.layers.BatchNormalization(),
    tf.keras.layers.Conv2D(256, (3, 3), padding="same", activation="relu"),
    tf.keras.layers.BatchNormalization(),
    tf.keras.layers.MaxPooling2D(pool_size=(2, 2)),
    tf.keras.layers.Dropout(0.35),

    # GlobalAveragePooling instead of Flatten - smaller, faster model
    tf.keras.layers.GlobalAveragePooling2D(),
    tf.keras.layers.Dense(128, activation="relu"),
    tf.keras.layers.BatchNormalization(),
    tf.keras.layers.Dropout(0.40),

    # 7 FER2013 emotions
    tf.keras.layers.Dense(7, activation="softmax")
])


# ============================================================
# Part 5: Compile the model (with label smoothing for better generalization)
# ============================================================

model.compile(
    optimizer=tf.keras.optimizers.Adam(learning_rate=0.001),
    loss=tf.keras.losses.CategoricalCrossentropy(label_smoothing=0.1),
    metrics=["accuracy"]
)


# ============================================================
# Part 6: Display model
# ============================================================

print("\n================ MODEL SUMMARY ================\n")
model.summary()


# ============================================================
# Part 7-9: Callbacks - save best model, stop early, reduce learning rate
# ============================================================

checkpoint = ModelCheckpoint(
    "emotion_model_v2_best.keras",
    monitor="val_accuracy",
    save_best_only=True,
    mode="max",
    verbose=1
)

early_stop = EarlyStopping(
    monitor="val_accuracy",
    patience=8,
    mode="max",
    restore_best_weights=True,
    verbose=1
)

reduce_lr = ReduceLROnPlateau(
    monitor="val_accuracy",
    factor=0.5,
    patience=3,
    mode="max",
    min_lr=1e-6,
    verbose=1
)


# ============================================================
# Part 10: Train
# ============================================================

print("\n================ STARTING TRAINING ================\n")

history = model.fit(
    train_generator,
    validation_data=validation_generator,
    epochs=40,
    class_weight=class_weights,
    callbacks=[checkpoint, early_stop, reduce_lr]
)


# ============================================================
# Part 11: Evaluate on TEST data
# ============================================================

print("\n================ TESTING MODEL ================\n")

test_loss, test_accuracy = model.evaluate(test_generator, verbose=1)

print("\n========================================")
print(f"Test Accuracy: {test_accuracy:.4f}")
print(f"Test Loss:     {test_loss:.4f}")
print("========================================")


# ============================================================
# Part 12: Finished
# ============================================================

print("\nTraining complete!")
print("Best model saved as: emotion_model_v2_best.keras")
print("Your original model is untouched: emotion_model_best.keras")