# Part 1: Import the tools we need
import tensorflow as tf
from tensorflow.keras.preprocessing.image import ImageDataGenerator
from tensorflow.keras.callbacks import ModelCheckpoint

# Part 2: Point to our dataset folders
train_dir = "dataset/FER2013/train"
test_dir = "dataset/FER2013/test"

# Part 3: Prepare the images for training
# - rescale: normalize pixel values (0-255 -> 0-1)
# - rotation_range, zoom_range, horizontal_flip: data augmentation (Chapter 3 requirement)
# - validation_split: holds back 10% of the TRAIN folder as validation data
train_datagen = ImageDataGenerator(
    rescale=1./255,
    rotation_range=15,
    zoom_range=0.15,
    horizontal_flip=True,
    validation_split=0.1
)

# Test data is never augmented - only normalized, so evaluation reflects real performance
test_datagen = ImageDataGenerator(rescale=1./255)

train_generator = train_datagen.flow_from_directory(
    train_dir,
    target_size=(48, 48),
    color_mode="grayscale",
    batch_size=64,
    class_mode="categorical",
    subset="training"
)

validation_generator = train_datagen.flow_from_directory(
    train_dir,
    target_size=(48, 48),
    color_mode="grayscale",
    batch_size=64,
    class_mode="categorical",
    subset="validation"
)

test_generator = test_datagen.flow_from_directory(
    test_dir,
    target_size=(48, 48),
    color_mode="grayscale",
    batch_size=64,
    class_mode="categorical",
    shuffle=False
)

print("Classes found:", train_generator.class_indices)
print("Training images:", train_generator.samples)
print("Validation images:", validation_generator.samples)
print("Test images:", test_generator.samples)

# Part 4: Build the CNN model
model = tf.keras.Sequential([
    tf.keras.layers.Conv2D(32, (3, 3), activation="relu", input_shape=(48, 48, 1)),
    tf.keras.layers.MaxPooling2D(2, 2),

    tf.keras.layers.Conv2D(64, (3, 3), activation="relu"),
    tf.keras.layers.MaxPooling2D(2, 2),

    tf.keras.layers.Conv2D(128, (3, 3), activation="relu"),
    tf.keras.layers.MaxPooling2D(2, 2),

    tf.keras.layers.Flatten(),
    tf.keras.layers.Dense(256, activation="relu"),
    tf.keras.layers.Dropout(0.5),
    tf.keras.layers.Dense(7, activation="softmax")
])

model.compile(
    optimizer="adam",
    loss="categorical_crossentropy",
    metrics=["accuracy"]
)

model.summary()

# Part 5: Train the model, using validation data to monitor progress
# ModelCheckpoint saves ONLY the best-performing version (based on validation accuracy)
# instead of just whatever the model looks like after the last epoch
checkpoint = ModelCheckpoint(
    "emotion_model_best.keras",
    monitor="val_accuracy",
    save_best_only=True,
    verbose=1
)

history = model.fit(
    train_generator,
    validation_data=validation_generator,
    epochs=20,
    callbacks=[checkpoint]
)

# Part 6: Evaluate on the held-out TEST set (never seen during training)
test_loss, test_accuracy = model.evaluate(test_generator)
print(f"Final test accuracy: {test_accuracy:.4f}")
print(f"Final test loss: {test_loss:.4f}")

print("Training complete!")
print("Best model (by validation accuracy) saved as emotion_model_best.keras")