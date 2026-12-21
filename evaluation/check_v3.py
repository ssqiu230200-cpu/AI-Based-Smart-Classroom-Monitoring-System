# Training history (model v3 experiment): rebuilds the v3.1 network with channel attention and checks its test
# accuracy on dataset/FER2013/test. Not used by the dashboard. Run from the project folder.
import tensorflow as tf
from tensorflow import keras
from tensorflow.keras import layers


# ============================================================
# CHANNEL ATTENTION
# ============================================================

@tf.keras.utils.register_keras_serializable(package="SmartClassroom")
class ChannelAttention(layers.Layer):

    def __init__(self, ratio=8, **kwargs):
        super().__init__(**kwargs)
        self.ratio = ratio

    def build(self, input_shape):
        channels = int(input_shape[-1])
        hidden = max(channels // self.ratio, 1)
        self.shared_dense_1 = layers.Dense(hidden, activation="relu")
        self.shared_dense_2 = layers.Dense(channels)
        super().build(input_shape)

    def call(self, inputs):
        avg_pool = tf.reduce_mean(inputs, axis=[1, 2])
        max_pool = tf.reduce_max(inputs, axis=[1, 2])
        avg_out = self.shared_dense_2(self.shared_dense_1(avg_pool))
        max_out = self.shared_dense_2(self.shared_dense_1(max_pool))
        attention = tf.nn.sigmoid(avg_out + max_out)
        attention = tf.reshape(attention, [-1, 1, 1, tf.shape(attention)[-1]])
        return inputs * attention

    def get_config(self):
        config = super().get_config()
        config.update({"ratio": self.ratio})
        return config


# ============================================================
# SPATIAL ATTENTION
# ============================================================

@tf.keras.utils.register_keras_serializable(package="SmartClassroom")
class SpatialAttention(layers.Layer):

    def __init__(self, kernel_size=7, **kwargs):
        super().__init__(**kwargs)
        self.kernel_size = kernel_size
        self.conv = layers.Conv2D(filters=1, kernel_size=kernel_size, padding="same", activation="sigmoid")

    def call(self, inputs):
        avg_pool = tf.reduce_mean(inputs, axis=-1, keepdims=True)
        max_pool = tf.reduce_max(inputs, axis=-1, keepdims=True)
        combined = tf.concat([avg_pool, max_pool], axis=-1)
        attention = self.conv(combined)
        return inputs * attention

    def get_config(self):
        config = super().get_config()
        config.update({"kernel_size": self.kernel_size})
        return config


# ============================================================
# CBAM
# ============================================================

@tf.keras.utils.register_keras_serializable(package="SmartClassroom")
class CBAM(layers.Layer):

    def __init__(self, ratio=8, kernel_size=7, **kwargs):
        super().__init__(**kwargs)
        self.ratio = ratio
        self.kernel_size = kernel_size
        self.channel_attention = ChannelAttention(ratio=ratio)
        self.spatial_attention = SpatialAttention(kernel_size=kernel_size)

    def call(self, inputs):
        x = self.channel_attention(inputs)
        x = self.spatial_attention(x)
        return x

    def get_config(self):
        config = super().get_config()
        config.update({"ratio": self.ratio, "kernel_size": self.kernel_size})
        return config


# ============================================================
# LOAD EXISTING V3 MODEL
# ============================================================

print("=" * 70)
print("CHECKING EXISTING V3 MODEL")
print("=" * 70)

print()
print("TensorFlow version:", tf.__version__)

print()
print("Loading emotion_model_v3_best.keras...")

model = keras.models.load_model(
    "models/emotion_model_v3_best.keras",
    custom_objects={
        "ChannelAttention": ChannelAttention,
        "SpatialAttention": SpatialAttention,
        "CBAM": CBAM
    }
)

print()
print("=" * 70)
print("SUCCESS!")
print("=" * 70)

print()
print("Model name:")
print(model.name)

print()
print("Total parameters:")
print(f"{model.count_params():,}")

print()
print("V3 model loaded correctly.")


# ============================================================
# EVALUATE ON TEST SET
# ============================================================

print()
print("=" * 70)
print("EVALUATING ON TEST SET")
print("=" * 70)

test_ds = tf.keras.utils.image_dataset_from_directory(
    "dataset/FER2013/test",
    labels="inferred",
    label_mode="categorical",
    color_mode="rgb",
    image_size=(96, 96),
    batch_size=64,
    shuffle=False
)

model.compile(
    optimizer=keras.optimizers.AdamW(learning_rate=1e-5),
    loss=keras.losses.CategoricalCrossentropy(label_smoothing=0.06),
    metrics=["accuracy"]
)

results = model.evaluate(test_ds, verbose=1)

print()
print("=" * 70)
print(f"V3 Test Accuracy: {results[1]:.4f}")
print(f"V3 Test Loss: {results[0]:.4f}")
print("=" * 70)

print()
print("=" * 70)
print("V3 CHECK COMPLETE")
print("=" * 70)