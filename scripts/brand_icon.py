#!/usr/bin/env python3
"""Render the brand icons of the integration (Home Assistant 2026.3+).

custom_components/ikea_obegransad_led/brand/icon.png (256x256) and
icon@2x.png (512x512): the 16x16 LED matrix of the lamp showing a graph, on
the dark panel of an OBEGRÄNSAD. A light rim keeps it visible on dark themes.

    python scripts/brand_icon.py

Needs Pillow (installed with Home Assistant: requirements-test.txt).
"""

from __future__ import annotations

import argparse
import io
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
BRAND = ROOT / "custom_components" / "ikea_obegransad_led" / "brand"
SIZES = {"icon.png": 256, "icon@2x.png": 512}
#: Rendered this many times larger, then scaled down (anti-aliasing).
SUPERSAMPLE = 4

LEDS = 16
#: Height of each column of the graph, in LEDs (a wave, like a sensor graph).
GRAPH = (3, 5, 8, 11, 13, 12, 9, 6, 4, 5, 8, 12, 14, 13, 10, 7)
PANEL = (21, 21, 21, 255)
RIM = (96, 96, 96, 255)
UNLIT = (48, 48, 48, 255)
#: Colour of the lit LEDs from the bottom row (amber) to the top (warm white).
BOTTOM = (255, 128, 24)
TOP = (255, 242, 204)


def _lit(row_from_bottom: int) -> tuple[int, int, int, int]:
    t = row_from_bottom / (LEDS - 1)
    r, g, b = (round(lo + (hi - lo) * t) for lo, hi in zip(BOTTOM, TOP, strict=True))
    return (r, g, b, 255)


def render(size: int) -> Image.Image:
    """The icon, ``size`` pixels square, transparent around the panel."""
    big = size * SUPERSAMPLE
    image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    margin = round(big * 0.02)
    rim = max(1, round(big * 0.018))
    radius = round(big * 0.16)
    box = (margin, margin, big - margin - 1, big - margin - 1)
    draw.rounded_rectangle(box, radius=radius, fill=PANEL, outline=RIM, width=rim)

    inner = big - 2 * (margin + rim) - 2 * round(big * 0.07)
    start = (big - inner) / 2
    pitch = inner / LEDS
    dot = pitch * 0.72
    for column, height in enumerate(GRAPH):
        for row in range(LEDS):
            from_bottom = LEDS - 1 - row
            color = _lit(from_bottom) if from_bottom < height else UNLIT
            x = start + column * pitch + (pitch - dot) / 2
            y = start + row * pitch + (pitch - dot) / 2
            draw.ellipse((x, y, x + dot, y + dot), fill=color)
    return image.resize((size, size), Image.Resampling.LANCZOS)


def png(image: Image.Image) -> bytes:
    """PNG bytes, without metadata."""
    output = io.BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue()


def main(argv: list[str] | None = None) -> int:
    """Write the icons."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.parse_args(argv)
    BRAND.mkdir(parents=True, exist_ok=True)
    for name, size in SIZES.items():
        path = BRAND / name
        path.write_bytes(png(render(size)))
        print(f"wrote {path.relative_to(ROOT)} ({size}x{size})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
