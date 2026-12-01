import os
import numpy as np
import tensorflow as tf

from tensorflow import keras
from tensorflow.keras import layers
from sklearn.utils.class_weight import compute_class_weight


# ============================================================
# SMART CLASSROOM MONITORING SYSTEM
# V3.1 FER2013-OPTIMIZED EMOTION MODEL
#
# Improvements over V2:
# - Proper train / validation / test separation
# - Residual CNN blocks
# - SE attention
# - Stronger FER2013 augmentation
# - Label smoothing
# - Class balancing
# - AdamW
# - Two-stage training
# - Checkpoint recovery
# - Test set NEVER used during training
# ============================================================


# ============================================================
# SETTINGS
# ============================================================

DATASET_DIR = "dataset/FER2013"

TRAIN_DIR = os.path.join(
    DATASET_DIR,
    "train"
)

TEST_DIR = os.path.join(
    DATASET_DIR,
    "test"
)

IMG_SIZE = (48, 48)

BATCH_SIZE = 64

NUM_CLASSES = 7

VALIDATION_SPLIT = 0.10

STAGE1_EPOCHS = 5

STAGE2_EPOCHS = 10

SEED = 42

CLASS_NAMES = [
    "angry",
    "disgust",
    "fear",
    "happy",
    "neutral",
    "sad",
    "surprise"
]


tf.keras.utils.set_random_seed(SEED)


# ============================================================
# START
# ============================================================

print("=" * 70)
print("V3.1 FER2013-OPTIMIZED EMOTION RECOGNITION")
print("=" * 70)

print()

print("TensorFlow:", tf.__version__)

print("Image size:", IMG_SIZE)

print("Batch size:", BATCH_SIZE)

print("Validation split:", VALIDATION_SPLIT)


# ============================================================
# LOAD TRAINING DATA
# ============================================================

print()
print("Loading training dataset...")


train_ds = tf.keras.utils.image_dataset_from_directory(

    TRAIN_DIR,

    labels="inferred",

    label_mode="categorical",

    color_mode="grayscale",

    image_size=IMG_SIZE,

    batch_size=BATCH_SIZE,

    shuffle=True,

    seed=SEED,

    validation_split=VALIDATION_SPLIT,

    subset="training"
)


val_ds = tf.keras.utils.image_dataset_from_directory(

    TRAIN_DIR,

    labels="inferred",

    label_mode="categorical",

    color_mode="grayscale",

    image_size=IMG_SIZE,

    batch_size=BATCH_SIZE,

    shuffle=False,

    seed=SEED,

    validation_split=VALIDATION_SPLIT,

    subset="validation"
)


# ============================================================
# LOAD TRUE TEST SET
# ============================================================

print()
print("Loading untouched test dataset...")


test_ds = tf.keras.utils.image_dataset_from_directory(

    TEST_DIR,

    labels="inferred",

    label_mode="categorical",

    color_mode="grayscale",

    image_size=IMG_SIZE,

    batch_size=BATCH_SIZE,

    shuffle=False
)


print()

print("Classes:")

print(train_ds.class_names)


# ============================================================
# DATA PIPELINE
# ============================================================

AUTOTUNE = tf.data.AUTOTUNE


train_ds = train_ds.prefetch(
    AUTOTUNE
)

val_ds = val_ds.prefetch(
    AUTOTUNE
)

test_ds = test_ds.prefetch(
    AUTOTUNE
)


# ============================================================
# CLASS COUNTS
# ============================================================

print()
print("Calculating training class distribution...")


class_counts = np.zeros(
    NUM_CLASSES,
    dtype=np.int64
)


for _, labels in train_ds.unbatch():

    class_index = int(
        tf.argmax(labels).numpy()
    )

    class_counts[class_index] += 1


print()

for i, name in enumerate(CLASS_NAMES):

    print(
        f"{name:10s}: {class_counts[i]}"
    )


# ============================================================
# CLASS WEIGHTS
# ============================================================

class_indices = np.arange(
    NUM_CLASSES
)


weights = compute_class_weight(

    class_weight="balanced",

    classes=class_indices,

    y=np.repeat(
        class_indices,
        class_counts
    )
)


# Avoid extreme weight for disgust.

weights = np.minimum(
    weights,
    3.0
)


class_weights = {

    i: float(weights[i])

    for i in range(NUM_CLASSES)
}


print()
print("Class weights:")


for i, name in enumerate(CLASS_NAMES):

    print(
        f"{name:10s}: "
        f"{class_weights[i]:.3f}"
    )


# ============================================================
# AUGMENTATION
# ============================================================

augmentation = keras.Sequential(

    [

        layers.RandomFlip(
            "horizontal"
        ),

        layers.RandomRotation(
            0.08
        ),

        layers.RandomTranslation(
            0.08,
            0.08
        ),

        layers.RandomZoom(
            0.10
        ),

        layers.RandomContrast(
            0.20
        )

    ],

    name="fer2013_augmentation"
)


# ============================================================
# SE ATTENTION
# ============================================================

@tf.keras.utils.register_keras_serializable(
    package="SmartClassroom"
)
class SEBlock(layers.Layer):

    def __init__(
        self,
        reduction=8,
        **kwargs
    ):

        super().__init__(**kwargs)

        self.reduction = reduction


    def build(
        self,
        input_shape
    ):

        channels = int(
            input_shape[-1]
        )

        hidden = max(
            channels // self.reduction,
            4
        )


        self.dense1 = layers.Dense(
            hidden,
            activation="relu"
        )


        self.dense2 = layers.Dense(
            channels,
            activation="sigmoid"
        )


        super().build(
            input_shape
        )


    def call(
        self,
        inputs
    ):

        x = tf.reduce_mean(
            inputs,
            axis=[1, 2]
        )


        x = self.dense1(x)

        x = self.dense2(x)


        x = tf.reshape(

            x,

            [
                -1,
                1,
                1,
                tf.shape(x)[-1]
            ]

        )


        return inputs * x


    def get_config(self):

        config = super().get_config()

        config.update({

            "reduction":
                self.reduction

        })

        return config


# ============================================================
# RESIDUAL BLOCK
# ============================================================

def residual_block(
    x,
    filters,
    stride=1,
    dropout=0.15
):

    shortcut = x


    # --------------------------------------------------------
    # First convolution
    # --------------------------------------------------------

    x = layers.Conv2D(

        filters,

        3,

        strides=stride,

        padding="same",

        use_bias=False

    )(x)


    x = layers.BatchNormalization()(x)

    x = layers.Activation(
        "relu"
    )(x)


    # --------------------------------------------------------
    # Second convolution
    # --------------------------------------------------------

    x = layers.Conv2D(

        filters,

        3,

        padding="same",

        use_bias=False

    )(x)


    x = layers.BatchNormalization()(x)


    # --------------------------------------------------------
    # SE attention
    # --------------------------------------------------------

    x = SEBlock(
        reduction=8
    )(x)


    # --------------------------------------------------------
    # Projection shortcut
    # --------------------------------------------------------

    if (
        stride != 1
        or shortcut.shape[-1] != filters
    ):

        shortcut = layers.Conv2D(

            filters,

            1,

            strides=stride,

            padding="same",

            use_bias=False

        )(shortcut)


        shortcut = layers.BatchNormalization()(
            shortcut
        )


    # --------------------------------------------------------
    # Residual connection
    # --------------------------------------------------------

    x = layers.Add()(
        [
            x,
            shortcut
        ]
    )


    x = layers.Activation(
        "relu"
    )(x)


    if dropout > 0:

        x = layers.Dropout(
            dropout
        )(x)


    return x


# ============================================================
# BUILD MODEL
# ============================================================

print()
print("Building V3.1 model...")


inputs = keras.Input(

    shape=(

        IMG_SIZE[0],

        IMG_SIZE[1],

        1

    ),

    name="face_input"

)


# Augmentation

x = augmentation(
    inputs
)


# ------------------------------------------------------------
# Initial feature extraction
# ------------------------------------------------------------

x = layers.Conv2D(

    32,

    3,

    padding="same",

    use_bias=False

)(x)


x = layers.BatchNormalization()(
    x
)


x = layers.Activation(
    "relu"
)(x)


# ------------------------------------------------------------
# Residual stage 1
# ------------------------------------------------------------

x = residual_block(

    x,

    32,

    stride=1,

    dropout=0.10

)


x = residual_block(

    x,

    32,

    stride=1,

    dropout=0.10

)


# ------------------------------------------------------------
# Residual stage 2
# ------------------------------------------------------------

x = residual_block(

    x,

    64,

    stride=2,

    dropout=0.15

)


x = residual_block(

    x,

    64,

    stride=1,

    dropout=0.15

)


# ------------------------------------------------------------
# Residual stage 3
# ------------------------------------------------------------

x = residual_block(

    x,

    128,

    stride=2,

    dropout=0.20

)


x = residual_block(

    x,

    128,

    stride=1,

    dropout=0.20

)


# ------------------------------------------------------------
# Residual stage 4
# ------------------------------------------------------------

x = residual_block(

    x,

    256,

    stride=2,

    dropout=0.25

)


x = residual_block(

    x,

    256,

    stride=1,

    dropout=0.25

)


# ============================================================
# GLOBAL POOLING
# ============================================================

x = layers.GlobalAveragePooling2D()(
    x
)


# ============================================================
# FEATURE REPRESENTATION
# ============================================================

x = layers.Dense(

    256,

    activation="relu"

)(x)


x = layers.BatchNormalization()(
    x
)


x = layers.Dropout(
    0.40
)(x)


# ============================================================
# OUTPUT
# ============================================================

outputs = layers.Dense(

    NUM_CLASSES,

    activation="softmax",

    name="emotion_output"

)(x)


# ============================================================
# CREATE MODEL
# ============================================================

model = keras.Model(

    inputs,

    outputs,

    name="EmotionCNN_V3_1_RES_SE"

)


print()

print(
    "Model created."
)


print()

print(
    "Total parameters:",
    f"{model.count_params():,}"
)


# ============================================================
# CALLBACKS
# ============================================================

checkpoint = keras.callbacks.ModelCheckpoint(

    "emotion_model_v31_best.keras",

    monitor="val_accuracy",

    save_best_only=True,

    verbose=1

)


early_stop = keras.callbacks.EarlyStopping(

    monitor="val_accuracy",

    patience=3,

    restore_best_weights=True,

    verbose=1

)


reduce_lr = keras.callbacks.ReduceLROnPlateau(

    monitor="val_loss",

    factor=0.5,

    patience=2,

    min_lr=1e-6,

    verbose=1

)


# ============================================================
# STAGE 1
# ============================================================

print()
print("=" * 70)

print(
    "STAGE 1 - INITIAL TRAINING"
)

print("=" * 70)


model.compile(

    optimizer=keras.optimizers.AdamW(

        learning_rate=3e-4,

        weight_decay=1e-4

    ),

    loss=keras.losses.CategoricalCrossentropy(

        label_smoothing=0.08

    ),

    metrics=[
        "accuracy"
    ]

)


history1 = model.fit(

    train_ds,

    validation_data=val_ds,

    epochs=STAGE1_EPOCHS,

    class_weight=class_weights,

    callbacks=[

        checkpoint,

        early_stop,

        reduce_lr

    ]

)


# ============================================================
# STAGE 2
# ============================================================

print()
print("=" * 70)

print(
    "STAGE 2 - FINE-TUNING"
)

print("=" * 70)


# Continue with smaller learning rate.

model.compile(

    optimizer=keras.optimizers.AdamW(

        learning_rate=5e-5,

        weight_decay=5e-5

    ),

    loss=keras.losses.CategoricalCrossentropy(

        label_smoothing=0.05

    ),

    metrics=[
        "accuracy"
    ]

)


history2 = model.fit(

    train_ds,

    validation_data=val_ds,

    epochs=STAGE2_EPOCHS,

    class_weight=class_weights,

    callbacks=[

        checkpoint,

        early_stop,

        reduce_lr

    ]

)


# ============================================================
# LOAD BEST MODEL
# ============================================================

print()
print("=" * 70)

print(
    "LOADING BEST V3.1 MODEL"
)

print("=" * 70)


best_model = keras.models.load_model(

    "emotion_model_v31_best.keras"

)


print()

print(
    "Best model loaded successfully."
)


# ============================================================
# FINAL TEST
# ============================================================

print()
print("=" * 70)

print(
    "FINAL TEST EVALUATION"
)

print("=" * 70)


test_results = best_model.evaluate(

    test_ds,

    verbose=1

)


print()

print(
    "FINAL V3.1 TEST RESULTS"
)


for name, value in zip(

    best_model.metrics_names,

    test_results

):

    print(

        f"{name}: {value:.4f}"

    )


# ============================================================
# SAVE SUMMARY
# ============================================================

model_size_mb = (

    os.path.getsize(

        "emotion_model_v31_best.keras"

    )

    / (1024 * 1024)

)


with open(

    "v31_training_summary.txt",

    "w",

    encoding="utf-8"

) as f:

    f.write(

        "AI-Based Smart Classroom Monitoring System\n"

    )

    f.write(

        "V3.1 FER2013 Optimized Emotion Recognition\n"

    )

    f.write(

        "=" * 70 + "\n\n"

    )

    f.write(

        "Architecture:\n"

    )

    f.write(

        "- Custom residual CNN\n"

    )

    f.write(

        "- Squeeze-and-Excitation attention\n"

    )

    f.write(

        "- Global Average Pooling\n"

    )

    f.write(

        "- Dense 256 feature layer\n"

    )

    f.write(

        "- 7-class emotion output\n\n"

    )

    f.write(

        "Training:\n"

    )

    f.write(

        "- FER2013 48x48 grayscale input\n"

    )

    f.write(

        "- Proper 90/10 train-validation split\n"

    )

    f.write(

        "- Untouched test set\n"

    )

    f.write(

        "- Class balancing\n"

    )

    f.write(

        "- Data augmentation\n"

    )

    f.write(

        "- Contrast augmentation\n"

    )

    f.write(

        "- AdamW\n"

    )

    f.write(

        "- Label smoothing\n\n"

    )

    f.write(

        "Results:\n"

    )

    for name, value in zip(

        best_model.metrics_names,

        test_results

    ):

        f.write(

            f"{name}: {value:.4f}\n"

        )


    f.write(

        f"\nParameters: "
        f"{best_model.count_params():,}\n"

    )


    f.write(

        f"Model size: "
        f"{model_size_mb:.2f} MB\n"

    )


# ============================================================
# COMPLETE
# ============================================================

print()
print("=" * 70)

print(
    "V3.1 TRAINING COMPLETE"
)

print("=" * 70)


print()

print(
    "Created:"
)

print(
    "emotion_model_v31_best.keras"
)

print(
    "v31_training_summary.txt"
)

print()

print(
    "IMPORTANT:"
)

print(
    "The test set was NOT used for model selection."
)

print()

print(
    "V3.1 is ready for comparison with V2."
)