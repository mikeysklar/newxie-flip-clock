# SPDX-FileCopyrightText: 2026 Adafruit Industries
#
# SPDX-License-Identifier: MIT-0

"""Render the Newxie static clock sprite sheet as a 4-bit indexed BMP.

Tiles (135x240 each, left to right): 0-9, colon, blank.
Palette index 0 is black (digit, hinge line, card corners). Indexes 1-15 are
random static that code.py animates by rotating palette entries.

Usage: python make_digits.py [OUT.bmp]  (default clock_digits.bmp)
"""

import random
import struct
import sys

from PIL import Image, ImageDraw, ImageFont

W, H = 135, 240
TILES = [str(d) for d in range(10)] + [":", " "]
FONT = "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf"
FONT_SIZE = 250
HINGE = 3  # px, black split line across the middle of each card
CORNER = 10  # px, rounded card corners
LEVELS = 15  # static uses palette indexes 1..LEVELS


def render_tile(char, font, rng):
    # Mask: 255 where the tile is black (glyph, hinge, corners).
    mask = Image.new("L", (W, H), 0)
    draw = ImageDraw.Draw(mask)
    if char.strip():
        left, top, right, bottom = draw.textbbox((0, 0), char, font=font)
        x = (W - (right - left)) // 2 - left
        y = (H - (bottom - top)) // 2 - top
        draw.text((x, y), char, fill=255, font=font)
    draw.rectangle((0, H // 2 - HINGE // 2, W - 1, H // 2 - HINGE // 2 + HINGE - 1), fill=255)
    card = Image.new("L", (W, H), 255)
    ImageDraw.Draw(card).rounded_rectangle((0, 0, W - 1, H - 1), radius=CORNER, fill=0)
    mask.paste(255, (0, 0), card)

    # Crisp edges: threshold the antialiased glyph instead of dithering it.
    px = mask.load()
    out = bytearray(W * H)
    for j in range(H):
        for i in range(W):
            out[j * W + i] = 0 if px[i, j] >= 128 else rng.randint(1, LEVELS)
    return out


def write_bmp4(path, width, height, pixels, palette):
    """Write a bottom-up 4-bit BMP. pixels is width*height palette indexes."""
    row_bytes = ((width + 1) // 2 + 3) & ~3
    image_size = row_bytes * height
    offset = 14 + 40 + 16 * 4
    with open(path, "wb") as f:
        f.write(b"BM" + struct.pack("<IHHI", offset + image_size, 0, 0, offset))
        f.write(struct.pack("<IiiHHIIiiII", 40, width, height, 1, 4, 0, image_size, 2835, 2835, 16, 16))
        for r, g, b in palette:
            f.write(bytes((b, g, r, 0)))
        for j in range(height - 1, -1, -1):
            row = bytearray(row_bytes)
            base = j * width
            for i in range(width):
                v = pixels[base + i]
                row[i // 2] |= v << 4 if i % 2 == 0 else v
            f.write(row)


def main():
    out_path = sys.argv[1] if len(sys.argv) > 1 else "clock_digits.bmp"
    font = ImageFont.truetype(FONT, FONT_SIZE)
    rng = random.Random(12068)
    sheet_w = W * len(TILES)
    sheet = bytearray(sheet_w * H)
    for t, char in enumerate(TILES):
        tile = render_tile(char, font, rng)
        for j in range(H):
            sheet[j * sheet_w + t * W : j * sheet_w + (t + 1) * W] = tile[j * W : (j + 1) * W]
    # Preview palette (grey ramp). code.py replaces it with the shifting-color one.
    palette = [(0, 0, 0)] + [(17 * k, 17 * k, 17 * k) for k in range(1, 16)]
    write_bmp4(out_path, sheet_w, H, sheet, palette)
    print(f"wrote {out_path}: {sheet_w}x{H}, {len(TILES)} tiles")


if __name__ == "__main__":
    main()
