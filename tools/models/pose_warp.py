# ============================================================
# SMART CLASSROOM - Upgrade Step G: "turned head" pictures for training v4 and for the side-face test
#
# A 48 x 48 face is treated like a flat card that turns around its vertical middle line by `yaw` degrees
# and is seen by a camera (perspective): the far half becomes narrower, the near half wider.
# This is a SIMPLE stand-in for a real head turn (a real nose also hides part of the far cheek),
# so results on these pictures show the trend, not the exact classroom accuracy.
# Memory only - nothing is saved.
# ============================================================

import math

import cv2
import numpy as np

SIZE = 48
FOCAL = 60.0                       # camera distance in pixels: smaller = stronger perspective


def yaw_warp(face, yaw):
    """The face turned by `yaw` degrees (positive = to one side, negative = to the other)."""
    if abs(yaw) < 0.5:
        return face
    angle = math.radians(yaw)
    half = SIZE / 2
    corners, turned = [], []
    for x, y in ((0, 0), (SIZE, 0), (SIZE, SIZE), (0, SIZE)):
        X, Y = x - half, y - half
        depth = FOCAL + X * math.sin(angle)              # the turned card: one side further away
        turned.append((half + FOCAL * X * math.cos(angle) / depth, half + FOCAL * Y / depth))
        corners.append((x, y))
    # Scale back so the face keeps about its height (the camera would see it at the same size)
    turned = np.float32(turned)
    turned = (turned - turned.mean(axis=0)) * (SIZE / (turned[:, 1].max() - turned[:, 1].min())) + half
    matrix = cv2.getPerspectiveTransform(np.float32(corners), turned.astype(np.float32))
    return cv2.warpPerspective(face, matrix, (SIZE, SIZE), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def low_resolution(face, rng, smallest=16, largest=40):
    """Final upgrade Part 2 (v4b): the face as a FAR camera sees it - made 16-40 px and enlarged to 48 again,
    sometimes a little blur, camera noise or JPEG compression (all in memory)."""
    face = np.clip(face, 0, 255).astype(np.uint8)
    size = int(rng.integers(smallest, largest + 1))
    face = cv2.resize(cv2.resize(face, (size, size), interpolation=cv2.INTER_AREA), (SIZE, SIZE))
    if rng.random() < 0.3:
        face = cv2.GaussianBlur(face, (0, 0), rng.uniform(0.3, 0.9))
    if rng.random() < 0.3:
        face = np.clip(face + rng.normal(0, rng.uniform(2, 6), face.shape), 0, 255).astype(np.uint8)
    if rng.random() < 0.3:
        ok, data = cv2.imencode(".jpg", face, [cv2.IMWRITE_JPEG_QUALITY, int(rng.integers(40, 91))])
        face = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)
    return face.astype(np.float32)


def augment(face, rng, max_yaw=40, max_rotation=20, yaw_chance=0.7, low_res_chance=0.0):
    """Training augmentation for v4: head turn (up to +-40 deg), rotation (+-20 deg), scale, brightness, mirror."""
    if rng.random() < yaw_chance:
        face = yaw_warp(face, rng.uniform(-max_yaw, max_yaw))
    rotation, scale = rng.uniform(-max_rotation, max_rotation), rng.uniform(0.85, 1.15)
    matrix = cv2.getRotationMatrix2D((SIZE / 2, SIZE / 2), rotation, scale)
    matrix[:, 2] += rng.uniform(-0.08, 0.08, size=2) * SIZE                  # small shift
    face = cv2.warpAffine(face, matrix, (SIZE, SIZE), borderMode=cv2.BORDER_REPLICATE)
    face = np.clip(face.astype(np.float32) * rng.uniform(0.6, 1.4), 0, 255)
    if rng.random() < low_res_chance:                                        # v4b: far, small faces
        face = low_resolution(face, rng)
    if rng.random() < 0.5:
        face = face[:, ::-1]
    return face
