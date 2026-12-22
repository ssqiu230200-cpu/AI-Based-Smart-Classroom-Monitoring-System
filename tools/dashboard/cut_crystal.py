# ============================================================
# SMART CLASSROOM - cut the login crystal out of the design reference (2026-11-23)
#   docs\design\login_reference.png  ->  static\img\crystal.webp  (+ crystal_small.webp for the sidebar)
# The dark purple background is removed with a soft mask made from the brightness above the background,
# feathered at the edges, so only the crystal, its gold rim light, the flare and the light pool stay.
# Run once:  python tools\dashboard\cut_crystal.py
# ============================================================

import os

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SOURCE = os.path.join(ROOT, "docs", "design", "login_reference.png")
OUT = os.path.join(ROOT, "static", "img")
BOX = (515, 50, 805, 472)          # x1, y1, x2, y2 in the 1280 x 720 reference (right of the headline text)


def soft_alpha(picture):
    """Alpha 0..1: how much brighter each pixel is than the dark background (smooth, no hard edge)."""
    border = np.concatenate([picture[:6].reshape(-1, 3), picture[-6:].reshape(-1, 3),
                             picture[:, -6:].reshape(-1, 3)])
    background = np.median(border, axis=0).astype(np.float32)
    lift = (picture.astype(np.float32) - background).max(axis=2)        # brightest channel above the background
    alpha = np.clip((lift - 8) / 70, 0, 1)
    alpha = alpha * alpha * (3 - 2 * alpha)                             # smoothstep: soft fade-out
    h, w = alpha.shape
    yy, xx = np.mgrid[0:h, 0:w]
    edge = np.minimum.reduce([xx * 6.0, w - 1 - xx, yy, h - 1 - yy]).astype(np.float32)   # left: the crystal tip is close
    alpha *= np.clip(edge / 26, 0, 1)                                   # feather the crop edges
    return alpha, background


def cut():
    x1, y1, x2, y2 = BOX
    picture = cv2.imread(SOURCE)[y1:y2, x1:x2]
    alpha, background = soft_alpha(picture)
    # remove the background colour from the semi-transparent pixels (no purple halo on other backgrounds)
    a = np.maximum(alpha[..., None], 1e-3)
    colour = np.clip((picture.astype(np.float32) - background * (1 - a)) / a, 0, 255)
    colour = np.where(alpha[..., None] > 0.02, colour, 0)
    rgba = np.dstack([colour.astype(np.uint8), (alpha * 255).astype(np.uint8)])
    os.makedirs(OUT, exist_ok=True)
    for name, width, quality in (("crystal.webp", 290, 88), ("crystal_small.webp", 64, 90)):
        height = round(rgba.shape[0] * width / rgba.shape[1])
        small = cv2.resize(rgba, (width, height), interpolation=cv2.INTER_AREA)
        path = os.path.join(OUT, name)
        cv2.imwrite(path, small, [cv2.IMWRITE_WEBP_QUALITY, quality])
        print(f"{name}: {width}x{height}, {os.path.getsize(path) / 1024:.1f} KB")


if __name__ == "__main__":
    cut()
