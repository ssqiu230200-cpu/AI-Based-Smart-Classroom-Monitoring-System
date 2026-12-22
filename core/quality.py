# ============================================================
# SMART CLASSROOM - Quality gate (final upgrade Step H, item 9)
# A face that is too dark or too blurry gives a guessed emotion. Then the emotion is skipped for this frame:
# the student is still counted with the head direction, only my CNN's answer is not used.
# Works on the face area of the grayscale picture in memory only - nothing is saved.
# ============================================================

import cv2

import config


def face_quality(gray, box):
    """None = good enough for my CNN, or the reason: "dark" or "blurry".
    brightness = average grey value of the face (0-255); sharpness = variance of the Laplacian of the face,
    made 48 x 48 when it is bigger (the size my CNN sees). A far face (under 48 px) is measured at its own size:
    enlarging it would make every far face look blurry."""
    if not config.QUALITY_GATE:
        return None
    x, y, w, h = box[:4]
    face = gray[max(0, y):y + h, max(0, x):x + w]
    if face.size == 0:
        return "dark"
    if float(face.mean()) < config.QUALITY_MIN_BRIGHTNESS:
        return "dark"
    if min(face.shape[:2]) > config.IMAGE_SIZE:
        face = cv2.resize(face, (config.IMAGE_SIZE, config.IMAGE_SIZE), interpolation=cv2.INTER_AREA)
    if sharpness(face) < config.QUALITY_MIN_SHARPNESS:
        return "blurry"
    return None


def sharpness(face48):
    """How sharp the face is, independent of the light: variance of the Laplacian (edges) divided by the variance
    of the face itself (its contrast). A darker picture has weaker edges AND less contrast, so the light cancels
    out - only blur lowers this number (measured in tools/evaluation/step_h_eval.py)."""
    face = face48.astype("float64")
    contrast = float(face.var())
    if contrast < 1.0:
        return 0.0                                  # a flat grey area: no face to read
    return float(cv2.Laplacian(face, cv2.CV_64F).var()) / contrast
