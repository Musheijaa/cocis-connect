"""Draws simple wordmark logos for the fictional sample sponsors (seed data only).

The spec forbids real logos in the repo, so each sample sponsor gets a generated mark: a
geometric symbol plus its name, as a transparent PNG. Nothing here is used for real sponsors,
who upload their own logo."""

from __future__ import annotations

import math
from io import BytesIO

from django.core.files.base import ContentFile
from PIL import Image, ImageDraw, ImageFont

W, H = 720, 240
SCALE = 2  # draw large, then downsample for smooth edges


def _poly(cx: float, cy: float, r: float, n: int, rot: float = 0) -> list[tuple[float, float]]:
    return [
        (cx + r * math.cos(rot + 2 * math.pi * i / n), cy + r * math.sin(rot + 2 * math.pi * i / n))
        for i in range(n)
    ]


def _mark(d: ImageDraw.ImageDraw, shape: str, box: tuple[int, int, int], c1: str, c2: str):
    cx, cy, r = box
    if shape == "hexagon":
        d.polygon(_poly(cx, cy, r, 6, math.pi / 6), fill=c1)
        d.polygon(_poly(cx, cy, r * 0.5, 6, math.pi / 6), fill=c2)
    elif shape == "mountain":
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=c2)
        d.polygon(
            [
                (cx - r * 0.95, cy + r * 0.45),
                (cx - r * 0.2, cy - r * 0.6),
                (cx + r * 0.2, cy),
                (cx + r * 0.45, cy - r * 0.3),
                (cx + r * 0.95, cy + r * 0.45),
            ],
            fill=c1,
        )
    elif shape == "waves":
        d.rounded_rectangle((cx - r, cy - r, cx + r, cy + r), radius=r * 0.35, fill=c1)
        for i, dy in enumerate((-0.35, 0.05, 0.45)):
            y = cy + r * dy
            pts = [
                (cx - r * 0.7 + t * r * 0.14, y + math.sin(t * 0.9) * r * 0.1) for t in range(11)
            ]
            d.line(pts, fill=c2 if i != 1 else "white", width=max(6, int(r * 0.13)), joint="curve")
    elif shape == "sun":
        for i in range(12):
            a = 2 * math.pi * i / 12
            d.line(
                [
                    (cx + r * 0.62 * math.cos(a), cy + r * 0.62 * math.sin(a)),
                    (cx + r * math.cos(a), cy + r * math.sin(a)),
                ],
                fill=c2,
                width=int(r * 0.14),
            )
        d.ellipse((cx - r * 0.5, cy - r * 0.5, cx + r * 0.5, cy + r * 0.5), fill=c1)
    elif shape == "bars":
        for i, h in enumerate((0.55, 0.95, 0.75, 1.3)):
            x = cx - r + i * r * 0.52
            d.rounded_rectangle(
                (x, cy + r * 0.65 - h * r, x + r * 0.38, cy + r * 0.65),
                radius=r * 0.08,
                fill=c1 if i % 2 else c2,
            )
    elif shape == "diamond":
        d.polygon(_poly(cx, cy, r, 4, 0), fill=c1)
        d.polygon(_poly(cx, cy, r * 0.55, 4, 0), fill="white")
        d.polygon(_poly(cx, cy, r * 0.3, 4, 0), fill=c2)
    elif shape == "circuit":
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=c1, width=int(r * 0.16))
        for dx, dy in ((-0.4, -0.4), (0.4, 0.1), (-0.1, 0.45)):
            d.ellipse(
                (
                    cx + r * dx - r * 0.13,
                    cy + r * dy - r * 0.13,
                    cx + r * dx + r * 0.13,
                    cy + r * dy + r * 0.13,
                ),
                fill=c2,
            )
        d.line(
            [
                (cx - r * 0.4, cy - r * 0.4),
                (cx + r * 0.4, cy + r * 0.1),
                (cx - r * 0.1, cy + r * 0.45),
            ],
            fill=c2,
            width=int(r * 0.08),
        )
    else:  # leaf
        d.ellipse((cx - r, cy - r * 0.55, cx + r, cy + r * 0.55), fill=c1)
        d.line(
            [(cx - r * 0.9, cy + r * 0.3), (cx + r * 0.8, cy - r * 0.2)],
            fill=c2,
            width=int(r * 0.12),
        )


def logo_png(
    name: str, tagline: str, shape: str, c1: str, c2: str, ink: str = "#14201a"
) -> ContentFile:
    w, h = W * SCALE, H * SCALE
    img = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    d = ImageDraw.Draw(img)
    r = int(h * 0.3)
    _mark(d, shape, (int(h * 0.5), h // 2, r), c1, c2)
    x = int(h * 0.95)
    size = int(h * 0.27)
    font = ImageFont.load_default(size=size)
    while d.textlength(name, font=font) > w - x - 20 and size > 20:
        size -= 4
        font = ImageFont.load_default(size=size)
    d.text((x, h * 0.5 - size * 0.15), name, font=font, fill=ink, anchor="ls")
    small = ImageFont.load_default(size=int(size * 0.42))
    d.text((x + 4, h * 0.5 + size * 0.55), tagline.upper(), font=small, fill=c1, anchor="ls")
    img = img.resize((W, H), Image.LANCZOS)
    bbox = img.getbbox()
    if bbox:
        pad = 12
        img = img.crop(
            (
                max(bbox[0] - pad, 0),
                max(bbox[1] - pad, 0),
                min(bbox[2] + pad, W),
                min(bbox[3] + pad, H),
            )
        )
    buf = BytesIO()
    img.save(buf, "PNG", optimize=True)
    return ContentFile(buf.getvalue())
