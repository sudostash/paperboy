"""Make Paperboy's app icon from its logo (build.sh runs this).

    python packaging/macos/make_icon.py build/Paperboy.icns   # the Mac app's icon
    python packaging/macos/make_icon.py docs/media/icon.svg   # the README's

The logo is one file, src/paperboy/app/static/logo.svg: a folded newspaper in ink with a
blue headline. The icon draws it on a newsprint tile in the shape macOS gives app icons
(a rounded square inset from the canvas edge). Pillow writes the .icns with every size
macOS asks for; the .svg is the same tile with the logo's own shapes on it.
"""
from __future__ import annotations

import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

LOGO = Path(__file__).resolve().parents[2] / "src/paperboy/app/static/logo.svg"
SIZE = 1024
TILE = (100, 100, 924, 924)     # macOS app icons fill 824 of 1024 pixels, centred
RADIUS = 185
PAPER, PAPER_DEEP = (247, 243, 234), (235, 227, 210)   # newsprint, lighter at the top
INK = (23, 25, 28)                                      # the logo's currentColor
MARK_SCALE = 824 * 0.6 / 32     # the logo's 32-unit box is 60% of the tile
MARK_CENTRE = (16.5, 16)        # the middle of the newspaper, in the logo's units
SVG = "{http://www.w3.org/2000/svg}"


# --- reading the logo ------------------------------------------------------------------


def shapes(logo: Path = LOGO) -> list[ET.Element]:
    """The logo's paths and rects, in drawing order."""
    root = ET.parse(logo).getroot()
    return [el for el in root if el.tag in (f"{SVG}path", f"{SVG}rect")]


def _colour(value: str | None):
    if value in (None, "none"):
        return None
    if value == "currentColor":
        return INK
    return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))


def _arc(start, rx, ry, rotation, large, sweep, end, steps=12):
    """Points along an SVG arc from *start* to *end* (SVG 1.1, appendix F.6.5)."""
    (x1, y1), (x2, y2) = start, end
    phi = math.radians(rotation)
    cos, sin = math.cos(phi), math.sin(phi)
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    x1p, y1p = cos * dx + sin * dy, -sin * dx + cos * dy
    scale = (x1p ** 2) / (rx ** 2) + (y1p ** 2) / (ry ** 2)
    if scale > 1:                                    # too small to reach: grow it
        rx, ry = rx * math.sqrt(scale), ry * math.sqrt(scale)
    num = rx ** 2 * ry ** 2 - rx ** 2 * y1p ** 2 - ry ** 2 * x1p ** 2
    den = rx ** 2 * y1p ** 2 + ry ** 2 * x1p ** 2
    root = math.sqrt(max(0.0, num / den)) * (-1 if large == sweep else 1)
    cxp, cyp = root * rx * y1p / ry, -root * ry * x1p / rx
    cx = cos * cxp - sin * cyp + (x1 + x2) / 2
    cy = sin * cxp + cos * cyp + (y1 + y2) / 2

    def angle(ux, uy):
        return math.atan2(uy, ux)
    a1 = angle((x1p - cxp) / rx, (y1p - cyp) / ry)
    a2 = angle((-x1p - cxp) / rx, (-y1p - cyp) / ry)
    delta = a2 - a1
    if sweep and delta < 0:
        delta += 2 * math.pi
    elif not sweep and delta > 0:
        delta -= 2 * math.pi
    points = []
    for i in range(1, steps + 1):
        a = a1 + delta * i / steps
        x, y = rx * math.cos(a), ry * math.sin(a)
        points.append((cos * x - sin * y + cx, sin * x + cos * y + cy))
    return points


def subpaths(d: str) -> list[tuple[list[tuple[float, float]], bool]]:
    """An SVG path's outline as lists of points, each with whether it is closed (the
    commands the logo uses: M, L, H, V, A and Z, absolute or relative)."""
    tokens = re.findall(r"[A-Za-z]|-?(?:\d+\.?\d*|\.\d+)", d)
    out, points, x, y, command, i = [], [], 0.0, 0.0, None, 0

    def num():
        nonlocal i
        i += 1
        return float(tokens[i - 1])
    while i < len(tokens):
        if tokens[i].isalpha():
            command = tokens[i]
            i += 1
        rel = command.islower()
        c = command.upper()
        if c == "Z":
            out.append((points, True))
            points = []
            continue
        if c == "M":
            if points:
                out.append((points, False))
            nx, ny = num(), num()
            x, y = (x + nx, y + ny) if rel else (nx, ny)
            points = [(x, y)]
            command = "l" if rel else "L"            # pairs after a move are lines
            continue
        if c == "L":
            nx, ny = num(), num()
            x, y = (x + nx, y + ny) if rel else (nx, ny)
        elif c == "H":
            n = num()
            x = x + n if rel else n
        elif c == "V":
            n = num()
            y = y + n if rel else n
        elif c == "A":
            rx, ry, rotation, large, sweep, nx, ny = (num() for _ in range(7))
            end = (x + nx, y + ny) if rel else (nx, ny)
            points.extend(_arc((x, y), rx, ry, rotation, int(large), int(sweep), end))
            x, y = end
            continue
        else:
            raise ValueError(f"the logo uses a path command make_icon can't draw: {c}")
        points.append((x, y))
    if points:
        out.append((points, False))
    return out


# --- drawing ---------------------------------------------------------------------------


def _mark(d: ImageDraw.ImageDraw, k: float, logo: Path) -> None:
    """Draw the logo on the tile (*k*: pixels per icon pixel)."""
    scale = MARK_SCALE * k

    def at(px, py):
        return ((SIZE / 2 + (px - MARK_CENTRE[0]) * MARK_SCALE) * k,
                (SIZE / 2 + (py - MARK_CENTRE[1]) * MARK_SCALE) * k)
    for el in shapes(logo):
        if el.tag == f"{SVG}rect":
            x, y = float(el.get("x")), float(el.get("y"))
            w, h = float(el.get("width")), float(el.get("height"))
            d.rounded_rectangle((*at(x, y), *at(x + w, y + h)),
                                radius=float(el.get("rx", 0)) * scale,
                                fill=_colour(el.get("fill")))
            continue
        stroke = _colour(el.get("stroke"))
        width = round(float(el.get("stroke-width", 1)) * scale)
        for points, closed in subpaths(el.get("d")):
            xy = [at(*p) for p in points]
            if closed:
                xy += xy[:2]                          # so the first corner joins too
            if stroke:
                d.line(xy, fill=stroke, width=width, joint="curve")
                if el.get("stroke-linecap") == "round" and not closed:
                    for cx, cy in (xy[0], xy[-1]):
                        d.ellipse((cx - width / 2, cy - width / 2, cx + width / 2,
                                   cy + width / 2), fill=stroke)


def draw(size: int = SIZE, logo: Path = LOGO) -> Image.Image:
    """The icon at *size* pixels (drawn four times larger, then made smaller, for smooth
    edges)."""
    k = 4 * size / SIZE
    big = round(SIZE * k)

    def px(v: float) -> int:
        return round(v * k)

    icon = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    tile = tuple(px(v) for v in TILE)
    shadow = Image.new("RGBA", icon.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        (tile[0], tile[1] + px(12), tile[2], tile[3] + px(12)), radius=px(RADIUS),
        fill=(0, 0, 0, 80))
    icon.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(px(14))))

    gradient = Image.new("RGBA", icon.size)
    shade = ImageDraw.Draw(gradient)
    for y in range(big):
        t = y / big
        colour = tuple(round(a + (b - a) * t) for a, b in zip(PAPER, PAPER_DEEP, strict=True))
        shade.line([(0, y), (big, y)], fill=colour + (255,))
    mask = Image.new("L", icon.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(tile, radius=px(RADIUS), fill=255)
    icon.paste(gradient, (0, 0), mask)

    _mark(ImageDraw.Draw(icon), k, logo)
    return icon.resize((size, size), Image.LANCZOS)


def svg(logo: Path = LOGO) -> str:
    """The icon as SVG: the tile, with the logo's own shapes on it."""
    body = "".join(ET.tostring(el, encoding="unicode").replace(
        ' xmlns:ns0="http://www.w3.org/2000/svg"', "").replace("ns0:", "")
        for el in shapes(logo))
    hex_ = "#{:02x}{:02x}{:02x}".format
    left, top, right, bottom = TILE
    tx = SIZE / 2 - MARK_CENTRE[0] * MARK_SCALE
    ty = SIZE / 2 - MARK_CENTRE[1] * MARK_SCALE
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SIZE} {SIZE}" '
        f'width="{SIZE}" height="{SIZE}" role="img" aria-label="Paperboy">'
        '<defs><linearGradient id="paper" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{hex_(*PAPER)}"/>'
        f'<stop offset="1" stop-color="{hex_(*PAPER_DEEP)}"/></linearGradient></defs>'
        f'<rect x="{left}" y="{top}" width="{right - left}" height="{bottom - top}" '
        f'rx="{RADIUS}" fill="url(#paper)"/>'
        f'<g color="{hex_(*INK)}" transform="translate({tx:g} {ty:g}) scale({MARK_SCALE:g})">'
        f"{body}</g></svg>\n")


def save(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".svg":
        path.write_text(svg(), encoding="utf-8")
    else:
        draw().save(path, format="ICNS")
    return path


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: make_icon.py <out.icns | out.svg>")
    print(save(Path(sys.argv[1])))
