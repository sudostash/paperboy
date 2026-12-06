"""Draw Paperboy's app icon and save it as an .icns file (build.sh runs this).

    python packaging/macos/make_icon.py build/Paperboy.icns

A white page with a folded corner and a blue P, on the app's blue, drawn at 1024 pixels
in the shape macOS gives app icons (a rounded square inset from the canvas edge). Pillow
writes the .icns with every size macOS asks for.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

SIZE = 1024
BLUE = (31, 94, 255)        # the app's --accent
DEEP = (22, 64, 200)
FONT = Path(__file__).resolve().parents[2] / "src/paperboy/fonts/DejaVuSans-Bold.ttf"


def draw(size: int = SIZE) -> Image.Image:
    """The icon at *size* pixels (drawn four times larger, then made smaller, for smooth
    edges)."""
    k = 4 * size / SIZE
    big = int(SIZE * k)

    def px(v: float) -> int:
        return round(v * k)

    icon = Image.new("RGBA", (big, big), (0, 0, 0, 0))

    # The rounded square: macOS app icons fill 824 of 1024 pixels, centred.
    tile = (px(100), px(100), px(924), px(924))
    shadow = Image.new("RGBA", icon.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        (tile[0], tile[1] + px(12), tile[2], tile[3] + px(12)), radius=px(185),
        fill=(0, 0, 0, 90))
    icon.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(px(14))))

    gradient = Image.new("RGBA", icon.size)
    shade = ImageDraw.Draw(gradient)
    for y in range(big):                       # lighter at the top, deeper below
        t = y / big
        colour = tuple(round(a + (b - a) * t) for a, b in zip(BLUE, DEEP, strict=True))
        shade.line([(0, y), (big, y)], fill=colour + (255,))
    mask = Image.new("L", icon.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(tile, radius=px(185), fill=255)
    icon.paste(gradient, (0, 0), mask)

    # The page, its top-right corner folded over.
    d = ImageDraw.Draw(icon)
    left, top, right, bottom, fold = px(292), px(222), px(732), px(802), px(130)
    d.polygon([(left, top), (right - fold, top), (right, top + fold), (right, bottom),
               (left, bottom)], fill=(255, 255, 255, 255))
    d.polygon([(right - fold, top), (right - fold, top + fold), (right, top + fold)],
              fill=(205, 219, 255, 255))

    # The P.
    font = ImageFont.truetype(str(FONT), px(400))
    d.text(((left + right) / 2, (top + bottom) / 2 + px(30)), "P", font=font, fill=BLUE,
           anchor="mm")
    return icon.resize((size, size), Image.LANCZOS)


def save(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    draw().save(path, format="ICNS")
    return path


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: make_icon.py <out.icns>")
    print(save(Path(sys.argv[1])))
