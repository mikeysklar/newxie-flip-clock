# SPDX-FileCopyrightText: 2026 Adafruit Industries
#
# SPDX-License-Identifier: MIT-0

"""Render the Newxie date-panel sprite sheet as a 4-bit indexed BMP.

Tiles are 67x120. Tiles 0-9 are day digits (small cards). Months follow as
two tiles each, so month m (0-11) is tiles 10 + 2m and 11 + 2m (a 134x120
card). The panel stacks the month card over two day-digit cards.
Same palette scheme as make_digits.py: index 0 black, 1-15 static.

Usage: python make_date.py [OUT.bmp]  (default clock_date.bmp)
"""

import random
import sys

from PIL import Image, ImageDraw, ImageFont

from make_digits import FONT, LEVELS, write_bmp4

TW, TH = 67, 120
MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()
CORNER = 8
GAP = 2  # px of black around each card so the cards read as separate


def fit_font(text, width, height):
    size = 200
    while size > 10:
        font = ImageFont.truetype(FONT, size)
        left, top, right, bottom = font.getbbox(text)
        if right - left <= width and bottom - top <= height:
            return font
        size -= 2
    return ImageFont.truetype(FONT, size)


def render_card(text, width, height, rng):
    mask = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle((GAP, GAP, width - 1 - GAP, height - 1 - GAP), radius=CORNER, fill=0)
    font = fit_font(text, width - 4 * GAP - 8, height - 4 * GAP - 16)
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    x = (width - (right - left)) // 2 - left
    y = (height - (bottom - top)) // 2 - top
    draw.text((x, y), text, fill=255, font=font)
    px = mask.load()
    out = bytearray(width * height)
    for j in range(height):
        for i in range(width):
            out[j * width + i] = 0 if px[i, j] >= 128 else rng.randint(1, LEVELS)
    return out


def main():
    out_path = sys.argv[1] if len(sys.argv) > 1 else "clock_date.bmp"
    rng = random.Random(342)
    tiles = 10 + 2 * len(MONTHS)
    sheet_w = TW * tiles
    sheet = bytearray(sheet_w * TH)

    def place(pixels, width, x0):
        for j in range(TH):
            sheet[j * sheet_w + x0 : j * sheet_w + x0 + width] = pixels[j * width : (j + 1) * width]

    for d in range(10):
        place(render_card(str(d), TW, TH, rng), TW, d * TW)
    for m, name in enumerate(MONTHS):
        place(render_card(name, 2 * TW, TH, rng), 2 * TW, (10 + 2 * m) * TW)

    palette = [(0, 0, 0)] + [(17 * k, 17 * k, 17 * k) for k in range(1, 16)]
    write_bmp4(out_path, sheet_w, TH, sheet, palette)
    print(f"wrote {out_path}: {sheet_w}x{TH}, {tiles} tiles of {TW}x{TH}")


if __name__ == "__main__":
    main()
