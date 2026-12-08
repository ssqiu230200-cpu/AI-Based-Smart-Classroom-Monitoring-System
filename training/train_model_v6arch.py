# ============================================================
# SMART CLASSROOM - CNN v6-arch (model upgrade Step 3): LAYER MODIFICATION experiment (asked by my supervisor)
#
# My CNN (same 4 conv blocks as v3 / v4b) with two changes in the top part:
#   1. Squeeze-and-Excitation (SE) attention block after the last conv block (Hu, Shen & Sun, CVPR 2018):
#      the 256 feature maps are averaged ("squeeze"), a tiny 2-layer network (256 -> 16 -> 256) gives each map a
#      weight 0-1 ("excitation"), and every map is multiplied by its weight. So the network learns WHICH features
#      matter for the face it sees (e.g. eyebrows / mouth for fear) - only ~8,500 extra weights.
#      Start: last SE bias = +3 (weight ~0.95), so at the beginning almost nothing changes.
#   2. Wider dense layer: 256 units instead of 128, dropout 0.5 instead of 0.4.
#   (Global average pooling instead of flatten: v4b already has it.)
# Start weights: the 4 conv blocks are COPIED from v4b (like v4c); the SE block and the new dense layers start new.
# Training: EXACTLY the same data and method as v4c (train_model_v4c.py): FER+ + RAF-DB + KDEF train, balanced,
#   RandAugment-style + far faces, label smoothing 0.1, phase A (blocks 1-2 frozen) + phase B, best epoch by
#   validation macro-F1. New file: emotion_model_v6arch_best.keras. v3/v4/v4b/v4c/v5 are only READ.
#
#   python train_model_v6arch.py --time     (about 5 minutes, trains nothing)
#   python train_model_v6arch.py            (the training; --resume continues after a stop)
# ============================================================

import sys

import numpy as np
from tensorflow.keras import layers, Model
from tensorflow.keras.models import load_model

import train_model_v4c as base

SE_RATIO = 16
DENSE_UNITS, DENSE_DROPOUT = 256, 0.5


def build_v6arch():
    old = load_model(base.START_MODEL, compile=False)                  # read only
    inputs = layers.Input((48, 48, 1))
    x = inputs
    copied = []
    for layer in old.layers:                                            # the 4 conv blocks (up to dropout_3)
        new = layer.__class__.from_config(layer.get_config())
        x = new(x)
        copied.append((new, layer))
        if layer.name == "dropout_3":
            break
    channels = x.shape[-1]
    # Squeeze-and-Excitation block
    s = layers.GlobalAveragePooling2D(name="se_squeeze")(x)
    s = layers.Dense(channels // SE_RATIO, activation="relu", name="se_reduce")(s)
    s = layers.Dense(channels, activation="sigmoid", name="se_expand", bias_initializer="ones")(s)
    s = layers.Reshape((1, 1, channels), name="se_reshape")(s)
    x = layers.Multiply(name="se_scale")([x, s])
    # top: global average pooling + WIDER dense layer
    x = layers.GlobalAveragePooling2D(name="global_average_pooling2d")(x)
    x = layers.Dense(DENSE_UNITS, activation="relu", name="dense_wide")(x)
    x = layers.BatchNormalization(name="batch_normalization_wide")(x)
    x = layers.Dropout(DENSE_DROPOUT, name="dropout_wide")(x)
    outputs = layers.Dense(7, activation="softmax", name="emotion")(x)
    model = Model(inputs, outputs, name="v6arch")
    for new, layer in copied:
        new.set_weights(layer.get_weights())
    expand = model.get_layer("se_expand")
    kernel, bias = expand.get_weights()
    expand.set_weights([kernel, np.full_like(bias, 3.0)])               # sigmoid(3) ~ 0.95: start ~ unchanged
    return model


base.NEW_MODEL = "models/emotion_model_v6arch_best.keras"
base.RUN = "v6arch"
base.start_model = build_v6arch

if __name__ == "__main__":
    if "--summary" in sys.argv:
        m = build_v6arch()
        m.summary()
        print("total weights:", m.count_params(), "(v4b: 1,209,831)")
    else:
        base.main()
