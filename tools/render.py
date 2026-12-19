#!/usr/bin/env python3
"""Render waves.py frames to a PNG screenshot or an animated GIF.

Development helper only; waves.py itself needs nothing but Python.
Needs Pillow:  pip install -r requirements-dev.txt

    python3 tools/render.py shot.png --size 160x50 --time 3
    python3 tools/render.py loop.gif --size 120x40 --fps 12
    python3 tools/render.py clip.gif --start 28 --seconds 18   # part of the loop
"""

import argparse
import os
import sys

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import waves  # noqa: E402

FONTS = [
    "/System/Library/Fonts/Menlo.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "C:/Windows/Fonts/consola.ttf",
]


def load_font(size):
    for path in FONTS:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


def render(t, grid, font, cw, ch):
    chars, rgb = waves.waves(t, grid)
    img = Image.new("RGB", (grid.cols * cw, grid.rows * ch), waves.BG)
    draw = ImageDraw.Draw(img)
    for i, c in enumerate(chars):
        if c == " ":
            continue
        r, col = divmod(i, grid.cols)
        colour = tuple(min(255, int(v)) for v in rgb[i])
        draw.text((col * cw, r * ch), c, font=font, fill=colour)
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", help="output .png (one frame) or .gif (whole loop)")
    ap.add_argument("--size", type=waves._size, default=(160, 50))
    ap.add_argument("--time", type=float, default=3.0, help="PNG: time of the frame")
    ap.add_argument("--fps", type=float, default=12, help="GIF: frames per second")
    ap.add_argument("--start", type=float, default=0.0, help="GIF: first frame time")
    ap.add_argument("--seconds", type=float, default=None,
                    help="GIF: length of the clip (default: the whole loop)")
    ap.add_argument("--font-size", type=int, default=12)
    args = ap.parse_args()

    font = load_font(args.font_size)
    cw = max(1, round(font.getlength("M")))
    ch = round(args.font_size * 1.2)
    grid = waves.Grid(*args.size)

    if args.out.lower().endswith(".gif"):
        n = int((args.seconds or waves.SECONDS) * args.fps)
        frames = [render(args.start + i / args.fps, grid, font, cw, ch) for i in range(n)]
        frames = [f.quantize(colors=64, method=Image.Quantize.MEDIANCUT) for f in frames]
        frames[0].save(args.out, save_all=True, append_images=frames[1:],
                       duration=round(1000 / args.fps), loop=0, optimize=True)
    else:
        render(args.time, grid, font, cw, ch).save(args.out)
    print(os.path.abspath(args.out))


if __name__ == "__main__":
    main()
