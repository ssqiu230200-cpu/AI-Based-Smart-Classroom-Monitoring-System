# ============================================================
# SMART CLASSROOM - Upgrade Step E: Grad-CAM - where does MY CNN (v3) look?
#
# Grad-CAM (Selvaraju et al., 2017): for the predicted emotion, take the gradient of its score with respect to the
# last convolution layer (conv2d_7, 6x6x256). The average gradient of each of the 256 feature maps says how important
# that map is; the weighted sum of the maps (only positive values) is the heatmap - the face areas that pushed the CNN
# towards that emotion. It is enlarged from 6x6 to 48x48 and laid over the face.
#
# Only the PUBLIC FER2013 test set is used (never classroom faces). Per emotion:
#   - 2 faces my CNN classified correctly, picked at random (fixed seed, so not hand-picked)
#   - the AVERAGE heatmap of up to 100 correctly classified faces (the typical pattern)
#   - how much of the heat lies on the eye band and on the mouth band (numbers for the report)
#
#   python tools\models\gradcam.py           (about 1 minute)
# Output: results\gradcam\  (grid + one picture per example + gradcam.json)
# ============================================================

import glob
import json
import os
import random
import sys

import cv2
import numpy as np
import tensorflow as tf

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from tensorflow.keras.models import load_model

LAYER = "conv2d_7"                     # the last convolution layer of my CNN (6 x 6 x 256)
FOLDER = os.path.join("results", "gradcam")
EXAMPLES, AVERAGE_OF = 2, 100
# Rows of a 48 x 48 FER2013 face (faces are roughly centred and upright): eye band and mouth band
EYE_ROWS, MOUTH_ROWS = (10, 24), (30, 44)


def gradcam_model(model):
    """The same CNN, but it also gives the output of the last convolution layer."""
    inputs = tf.keras.Input((config.IMAGE_SIZE, config.IMAGE_SIZE, 1))
    x, conv = inputs, None
    for layer in model.layers:
        x = layer(x)
        if layer.name == LAYER:
            conv = x
    return tf.keras.Model(inputs, [conv, x])


def heatmaps(cam_model, faces, classes):
    """Grad-CAM heatmap (48 x 48, values 0-1) of the given class for each face."""
    batch = tf.convert_to_tensor(faces[..., None], tf.float32)
    with tf.GradientTape() as tape:
        conv, predictions = cam_model(batch, training=False)
        scores = tf.gather(predictions, classes, axis=1, batch_dims=1)
    gradients = tape.gradient(scores, conv)                      # how the score changes with each map value
    weights = tf.reduce_mean(gradients, axis=(1, 2))             # importance of each of the 256 maps
    cams = tf.nn.relu(tf.einsum("bhwc,bc->bhw", conv, weights)).numpy()
    out = []
    for cam in cams:
        cam = cv2.resize(cam, (config.IMAGE_SIZE, config.IMAGE_SIZE), interpolation=cv2.INTER_CUBIC)
        cam = np.maximum(cam, 0)
        out.append(cam / cam.max() if cam.max() > 0 else cam)
    return np.array(out)


def overlay(face, heat, size=192):
    """The grey face with the heatmap in colour on top (red = most important)."""
    grey = cv2.cvtColor((face * 255).astype("uint8"), cv2.COLOR_GRAY2BGR)
    colour = cv2.applyColorMap((heat * 255).astype("uint8"), cv2.COLORMAP_JET)
    mixed = cv2.addWeighted(grey, 0.55, colour, 0.45, 0)
    return cv2.resize(mixed, (size, size), interpolation=cv2.INTER_CUBIC)


def band_share(heat, rows):
    return float(heat[rows[0]:rows[1]].sum() / heat.sum()) if heat.sum() else 0.0


def main():
    model = load_model(config.MODEL_PATH, compile=False)
    cam_model = gradcam_model(model)
    with open(config.LABELS_PATH) as f:
        labels = json.load(f)["labels"]
    rng = random.Random(0)
    os.makedirs(FOLDER, exist_ok=True)
    report = {"model": os.path.basename(config.MODEL_PATH), "layer": LAYER, "data": "FER2013 public test set",
              "eye_rows": EYE_ROWS, "mouth_rows": MOUTH_ROWS, "emotions": {}}
    grid = []
    for index, emotion in enumerate(labels):
        paths = sorted(glob.glob(os.path.join("dataset", "FER2013", "test", emotion, "*.jpg")))
        faces = np.array([cv2.imread(p, cv2.IMREAD_GRAYSCALE) for p in paths], "float32") / 255.0
        probabilities = model.predict(faces[..., None], batch_size=256, verbose=0)
        correct = [i for i in range(len(paths)) if int(np.argmax(probabilities[i])) == index]
        chosen = sorted(rng.sample(correct, EXAMPLES))
        average_set = rng.sample(correct, min(AVERAGE_OF, len(correct)))
        average = heatmaps(cam_model, faces[average_set], np.full(len(average_set), index)).mean(axis=0)
        average /= average.max()
        examples = heatmaps(cam_model, faces[chosen], np.full(EXAMPLES, index))
        row, saved = [], []
        for number, (i, heat) in enumerate(zip(chosen, examples), start=1):
            name = f"{emotion}_{number}.png"
            face_big = cv2.resize(cv2.cvtColor((faces[i] * 255).astype("uint8"), cv2.COLOR_GRAY2BGR), (192, 192),
                                  interpolation=cv2.INTER_CUBIC)
            cv2.imwrite(os.path.join(FOLDER, name), np.hstack([face_big, overlay(faces[i], heat)]))
            saved.append({"file": name, "test_image": os.path.basename(paths[i]),
                          "confidence": round(float(probabilities[i][index]) * 100, 1)})
            row.append((faces[i], heat, probabilities[i][index]))
        report["emotions"][emotion] = {
            "test_faces": len(paths), "correct": len(correct), "examples": saved,
            "average_of": len(average_set),
            "eye_band_share": round(100 * band_share(average, EYE_ROWS), 1),
            "mouth_band_share": round(100 * band_share(average, MOUTH_ROWS), 1)}
        grid.append((emotion, row, average))
        e = report["emotions"][emotion]
        print(f"{emotion:9} heat on eyes {e['eye_band_share']}% · mouth {e['mouth_band_share']}% (average of {len(average_set)})")
    draw_grid(grid)
    with open(os.path.join(FOLDER, "gradcam.json"), "w") as f:
        json.dump(report, f, indent=2)
    print(f"Saved {FOLDER}")


def draw_grid(grid):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(len(grid), 5, figsize=(9, 2.0 * len(grid)))
    for r, (emotion, row, average) in enumerate(grid):
        for c, (face, heat, confidence) in enumerate(row):
            axes[r, 2 * c].imshow(face, cmap="gray")
            axes[r, 2 * c].set_title(f"{emotion} {confidence * 100:.0f}%", fontsize=8)
            axes[r, 2 * c + 1].imshow(face, cmap="gray")
            axes[r, 2 * c + 1].imshow(heat, cmap="jet", alpha=0.45)
            axes[r, 2 * c + 1].set_title("Grad-CAM", fontsize=8)
        axes[r, 4].imshow(average, cmap="jet")
        for rows, colour in ((EYE_ROWS, "white"), (MOUTH_ROWS, "white")):
            axes[r, 4].axhline(rows[0], color=colour, linewidth=0.6, linestyle="--")
            axes[r, 4].axhline(rows[1], color=colour, linewidth=0.6, linestyle="--")
        axes[r, 4].set_title(f"{emotion}: average", fontsize=8)
    for ax in axes.flat:
        ax.axis("off")
    fig.suptitle("Grad-CAM of my CNN v3 (last conv layer) - FER2013 public test set", fontsize=10)
    fig.tight_layout()
    fig.savefig(os.path.join(FOLDER, "gradcam_grid.png"), dpi=130)
    plt.close(fig)


if __name__ == "__main__":
    main()
