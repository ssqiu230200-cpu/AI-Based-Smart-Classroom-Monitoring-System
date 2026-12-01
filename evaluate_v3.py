import os
import numpy as np
import tensorflow as tf

from tensorflow import keras
from tensorflow.keras import layers

from sklearn.metrics import (
    classification_report,
    confusion_matrix,
    accuracy_score,
    precision_score,
    recall_score,
    f1_score
)

import matplotlib.pyplot as plt


# ============================================================
# CBAM CUSTOM LAYERS
# ============================================================

@tf.keras.utils.register_keras_serializable(
    package="SmartClassroom"
)
class ChannelAttention(layers.Layer):

    def __init__(self, ratio=8, **kwargs):
        super().__init__(**kwargs)
        self.ratio = ratio

    def build(self, input_shape):

        channels = int(input_shape[-1])

        hidden = max(
            channels // self.ratio,
            1
        )

        self.shared_dense_1 = layers.Dense(
            hidden,
            activation="relu"
        )

        self.shared_dense_2 = layers.Dense(
            channels
        )

        super().build(input_shape)

    def call(self, inputs):

        avg_pool = tf.reduce_mean(
            inputs,
            axis=[1, 2]
        )

        max_pool = tf.reduce_max(
            inputs,
            axis=[1, 2]
        )

        avg_out = self.shared_dense_2(
            self.shared_dense_1(avg_pool)
        )

        max_out = self.shared_dense_2(
            self.shared_dense_1(max_pool)
        )

        attention = tf.nn.sigmoid(
            avg_out + max_out
        )

        attention = tf.reshape(
            attention,
            [
                -1,
                1,
                1,
                tf.shape(attention)[-1]
            ]
        )

        return inputs * attention

    def get_config(self):

        config = super().get_config()

        config.update({
            "ratio": self.ratio
        })

        return config


# ============================================================
# SPATIAL ATTENTION
# ============================================================

@tf.keras.utils.register_keras_serializable(
    package="SmartClassroom"
)
class SpatialAttention(layers.Layer):

    def __init__(self, kernel_size=7, **kwargs):

        super().__init__(**kwargs)

        self.kernel_size = kernel_size

        self.conv = layers.Conv2D(
            filters=1,
            kernel_size=kernel_size,
            padding="same",
            activation="sigmoid"
        )

    def call(self, inputs):

        avg_pool = tf.reduce_mean(
            inputs,
            axis=-1,
            keepdims=True
        )

        max_pool = tf.reduce_max(
            inputs,
            axis=-1,
            keepdims=True
        )

        combined = tf.concat(
            [
                avg_pool,
                max_pool
            ],
            axis=-1
        )

        attention = self.conv(
            combined
        )

        return inputs * attention

    def get_config(self):

        config = super().get_config()

        config.update({
            "kernel_size": self.kernel_size
        })

        return config


# ============================================================
# CBAM
# ============================================================

@tf.keras.utils.register_keras_serializable(
    package="SmartClassroom"
)
class CBAM(layers.Layer):

    def __init__(
        self,
        ratio=8,
        kernel_size=7,
        **kwargs
    ):

        super().__init__(**kwargs)

        self.ratio = ratio
        self.kernel_size = kernel_size

        self.channel_attention = ChannelAttention(
            ratio=ratio
        )

        self.spatial_attention = SpatialAttention(
            kernel_size=kernel_size
        )

    def call(self, inputs):

        x = self.channel_attention(
            inputs
        )

        x = self.spatial_attention(
            x
        )

        return x

    def get_config(self):

        config = super().get_config()

        config.update({
            "ratio": self.ratio,
            "kernel_size": self.kernel_size
        })

        return config


# ============================================================
# SETTINGS
# ============================================================

DATASET_DIR = "dataset/FER2013"

TEST_DIR = os.path.join(
    DATASET_DIR,
    "test"
)

IMG_SIZE = (96, 96)

BATCH_SIZE = 64

CLASS_NAMES = [
    "angry",
    "disgust",
    "fear",
    "happy",
    "neutral",
    "sad",
    "surprise"
]

MODEL_PATH = "emotion_model_v3_best.keras"


# ============================================================
# START
# ============================================================

print("=" * 70)
print("V3 MODEL EVALUATION")
print("=" * 70)

print()

print(
    "TensorFlow version:",
    tf.__version__
)

print(
    "Model:",
    MODEL_PATH
)

print(
    "Image size:",
    IMG_SIZE
)


# ============================================================
# LOAD TEST DATA
# ============================================================

print()
print("Loading test dataset...")


test_ds = tf.keras.utils.image_dataset_from_directory(

    TEST_DIR,

    labels="inferred",

    label_mode="int",

    color_mode="rgb",

    image_size=IMG_SIZE,

    batch_size=BATCH_SIZE,

    shuffle=False
)


print()

print(
    "Classes:",
    test_ds.class_names
)


# ============================================================
# LOAD MODEL
# ============================================================

print()
print("Loading V3 model...")


model = keras.models.load_model(

    MODEL_PATH,

    custom_objects={

        "ChannelAttention":
            ChannelAttention,

        "SpatialAttention":
            SpatialAttention,

        "CBAM":
            CBAM
    }
)


print()

print(
    "V3 model loaded successfully."
)


# ============================================================
# MODEL INFORMATION
# ============================================================

total_params = model.count_params()

model_size_mb = (
    os.path.getsize(
        MODEL_PATH
    )
    / (1024 * 1024)
)


print()

print(
    "Total parameters:",
    f"{total_params:,}"
)

print(
    "Model size:",
    f"{model_size_mb:.2f} MB"
)


# ============================================================
# PREDICTIONS
# ============================================================

print()
print("=" * 70)
print("GENERATING PREDICTIONS")
print("=" * 70)

print()

y_true = []

y_pred = []

y_probabilities = []


for images, labels in test_ds:

    predictions = model.predict(
        images,
        verbose=0
    )

    predicted_classes = np.argmax(
        predictions,
        axis=1
    )

    y_true.extend(
        labels.numpy()
    )

    y_pred.extend(
        predicted_classes
    )

    y_probabilities.extend(
        predictions
    )


y_true = np.array(y_true)

y_pred = np.array(y_pred)

y_probabilities = np.array(
    y_probabilities
)


# ============================================================
# BASIC METRICS
# ============================================================

accuracy = accuracy_score(
    y_true,
    y_pred
)

precision = precision_score(
    y_true,
    y_pred,
    average="macro",
    zero_division=0
)

recall = recall_score(
    y_true,
    y_pred,
    average="macro",
    zero_division=0
)

f1_macro = f1_score(
    y_true,
    y_pred,
    average="macro",
    zero_division=0
)

f1_weighted = f1_score(
    y_true,
    y_pred,
    average="weighted",
    zero_division=0
)


# ============================================================
# PRINT RESULTS
# ============================================================

print()
print("=" * 70)
print("V3 FINAL RESULTS")
print("=" * 70)

print()

print(
    f"Accuracy          : {accuracy:.4f}"
)

print(
    f"Accuracy (%)      : {accuracy * 100:.2f}%"
)

print(
    f"Macro Precision   : {precision:.4f}"
)

print(
    f"Macro Recall      : {recall:.4f}"
)

print(
    f"Macro F1-score    : {f1_macro:.4f}"
)

print(
    f"Weighted F1-score : {f1_weighted:.4f}"
)


# ============================================================
# CLASSIFICATION REPORT
# ============================================================

print()
print("=" * 70)
print("PER-CLASS PERFORMANCE")
print("=" * 70)

report = classification_report(

    y_true,

    y_pred,

    target_names=CLASS_NAMES,

    digits=4,

    zero_division=0
)

print()

print(report)


# ============================================================
# CONFUSION MATRIX
# ============================================================

cm = confusion_matrix(
    y_true,
    y_pred
)


print()
print("=" * 70)
print("CONFUSION MATRIX")
print("=" * 70)

print()

print(cm)


# ============================================================
# SAVE CONFUSION MATRIX IMAGE
# ============================================================

plt.figure(
    figsize=(9, 8)
)

plt.imshow(
    cm,
    interpolation="nearest"
)

plt.title(
    "V3 Emotion Recognition - Confusion Matrix"
)

plt.colorbar()

tick_marks = np.arange(
    len(CLASS_NAMES)
)

plt.xticks(
    tick_marks,
    CLASS_NAMES,
    rotation=45,
    ha="right"
)

plt.yticks(
    tick_marks,
    CLASS_NAMES
)


threshold = cm.max() / 2.0


for i in range(
    cm.shape[0]
):

    for j in range(
        cm.shape[1]
    ):

        plt.text(

            j,
            i,

            str(cm[i, j]),

            horizontalalignment="center",

            color=(
                "white"
                if cm[i, j] > threshold
                else "black"
            )
        )


plt.ylabel(
    "True Emotion"
)

plt.xlabel(
    "Predicted Emotion"
)

plt.tight_layout()


plt.savefig(
    "confusion_matrix_v3.png",
    dpi=300,
    bbox_inches="tight"
)

plt.close()


# ============================================================
# SAVE TEXT REPORT
# ============================================================

with open(

    "evaluation_report_v3.txt",

    "w",

    encoding="utf-8"

) as f:

    f.write(
        "AI-Based Smart Classroom Monitoring System\n"
    )

    f.write(
        "V3 Emotion Recognition Evaluation\n"
    )

    f.write(
        "=" * 70 + "\n\n"
    )

    f.write(
        "MODEL INFORMATION\n"
    )

    f.write(
        "-" * 70 + "\n"
    )

    f.write(
        "Architecture: EfficientNetB0 + CBAM\n"
    )

    f.write(
        f"Image size: {IMG_SIZE}\n"
    )

    f.write(
        f"Parameters: {total_params:,}\n"
    )

    f.write(
        f"Model size: {model_size_mb:.2f} MB\n\n"
    )

    f.write(
        "OVERALL PERFORMANCE\n"
    )

    f.write(
        "-" * 70 + "\n"
    )

    f.write(
        f"Accuracy: {accuracy:.4f} "
        f"({accuracy * 100:.2f}%)\n"
    )

    f.write(
        f"Macro Precision: {precision:.4f}\n"
    )

    f.write(
        f"Macro Recall: {recall:.4f}\n"
    )

    f.write(
        f"Macro F1-score: {f1_macro:.4f}\n"
    )

    f.write(
        f"Weighted F1-score: {f1_weighted:.4f}\n\n"
    )

    f.write(
        "PER-CLASS PERFORMANCE\n"
    )

    f.write(
        "-" * 70 + "\n"
    )

    f.write(
        report
    )

    f.write(
        "\n\nCONFUSION MATRIX\n"
    )

    f.write(
        "-" * 70 + "\n"
    )

    f.write(
        np.array2string(cm)
    )


# ============================================================
# COMPLETE
# ============================================================

print()
print("=" * 70)
print("EVALUATION COMPLETE")
print("=" * 70)

print()

print(
    "Created:"
)

print(
    "  confusion_matrix_v3.png"
)

print(
    "  evaluation_report_v3.txt"
)

print()

print(
    "V3 Accuracy:",
    f"{accuracy * 100:.2f}%"
)

print(
    "V3 Macro F1:",
    f"{f1_macro:.4f}"
)

print()

print(
    "No training was performed."
)

print(
    "Your existing V3 model was evaluated."
)