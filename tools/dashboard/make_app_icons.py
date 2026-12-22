# ============================================================
# SMART CLASSROOM - the browser tab icon
# Draws the dashboard logo (a white smiley on a navy-blue square) with Pillow and saves:
#   static/icons/icon-192.png
#
#   python tools\dashboard\make_app_icons.py
# ============================================================

import os

from PIL import Image, ImageDraw

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FOLDER = os.path.join(PROJECT, "static", "icons")
TOP, BOTTOM = (41, 82, 179), (10, 22, 60)          # #2952B3 -> dark navy (the dashboard colours)


def draw_icon(size):
    big = size * 4                                   # draw 4x bigger, then shrink = smooth edges
    image = Image.new("RGB", (big, big))
    pixels = image.load()
    for y in range(big):                             # top-to-bottom colour gradient
        f = y / (big - 1)
        colour = tuple(round(a + (b - a) * f) for a, b in zip(TOP, BOTTOM))
        for x in range(big):
            pixels[x, y] = colour
    pen = ImageDraw.Draw(image)
    c, r, w = big / 2, big * 0.30, max(4, round(big * 0.045))
    pen.ellipse((c - r, c - r, c + r, c + r), outline="white", width=w)                       # face
    eye = big * 0.035
    for dx in (-0.33, 0.33):                                                                  # eyes
        ex, ey = c + dx * r, c - 0.22 * r
        pen.ellipse((ex - eye, ey - eye, ex + eye, ey + eye), fill="white")
    pen.arc((c - 0.5 * r, c - 0.25 * r, c + 0.5 * r, c + 0.55 * r), start=20, end=160, fill="white", width=w)  # smile
    return image.resize((size, size), Image.LANCZOS)


def main():
    os.makedirs(FOLDER, exist_ok=True)
    for name, size in (("icon-192.png", 192),):
        draw_icon(size).save(os.path.join(FOLDER, name))
        print("saved", name)


if __name__ == "__main__":
    main()
