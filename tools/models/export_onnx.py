# ============================================================
# SMART CLASSROOM - Final upgrade Part 5: my CNNs as ONNX files (faster on the laptop CPU)
#
# Reads v3 and v4b (.keras files are only READ, never changed) and writes the SAME network with the SAME weights
# as an ONNX file, which ONNX Runtime runs on the CPU. Any number of faces in one batch (48 x 48 x 1).
#
#   python tools\models\export_onnx.py          (about 1 minute)
# Output: emotion_model_v3.onnx, emotion_model_v4b.onnx (and v4 as fallback) in the project folder.
# The check that the answers stay the same is in tools\speed_part5.py.
# ============================================================

import os
import sys

import tensorflow as tf
import tf2onnx
from tensorflow.keras.models import load_model

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config


def export(name):
    source = os.path.join(config.MODELS_DIR, config.MODEL_FILES[name])
    target = os.path.join(config.MODELS_DIR, config.ONNX_FILES[name])
    if not os.path.exists(source):
        print(f"{name}: {os.path.basename(source)} not found - skipped")
        return
    model = load_model(source, compile=False)
    run = tf.function(lambda batch: model(batch, training=False))
    signature = [tf.TensorSpec([None, config.IMAGE_SIZE, config.IMAGE_SIZE, 1], tf.float32, name="faces")]
    tf2onnx.convert.from_function(run, input_signature=signature, opset=17, output_path=target)
    print(f"{name}: {os.path.basename(source)} -> {os.path.basename(target)} "
          f"({os.path.getsize(target) / 1e6:.1f} MB)")


if __name__ == "__main__":
    for model_name in ("v3", "v4", "v4b"):
        export(model_name)
