from __future__ import annotations

import io
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from PIL import Image, ImageDraw, ImageFilter

from .models import HeroSlide, SiteSettings

# Makerere University look (user decisions, PLAN.md §8): colours sampled from screenshots of
# www.mak.ac.ug (Dec 2026). Header green #00a651 is deepened to #008642 so white text meets
# WCAG AA (4.5:1); heading red #c10e0e, Donate yellow #fbca54 and footer grey #3f434b are
# used as sampled. No University logo (needs Public Relations Office approval).
MAKERERE_THEME = {
    "branding_enabled": True,
    "brand_primary": "#008642",
    "brand_accent": "#c10e0e",
    "brand_dark": "#3f434b",
    "brand_highlight": "#fbca54",
}


# The University badge is never committed to the repo (spec §10: no real logos). Put the
# official file at local/brand/badge.png (git-ignored) or set BRAND_LOGO_FILE, then re-seed.
BADGE_ALT = "Makerere University badge"


def seed_site_settings(stdout=None) -> SiteSettings:
    site = SiteSettings.load()
    for field, value in MAKERERE_THEME.items():
        setattr(site, field, value)
    badge = Path(settings.BRAND_LOGO_FILE)
    if badge.is_file() and not site.brand_logo:
        site.brand_logo.save(
            f"badge{badge.suffix.lower()}", ContentFile(badge.read_bytes()), save=False
        )
        site.brand_logo_alt = BADGE_ALT
    site.save()
    seed_hero_slides(stdout)
    if stdout:
        stdout.write("  Makerere colours on (branding enabled)")
        stdout.write(
            "  Badge: " + ("shown" if site.brand_logo else f"not found at {badge} (optional)")
        )
    return site


# Placeholder slideshow photos: generated soft shapes, no real people, places or logos.
SLIDES = [
    ("Career Fair pitching (sample photo)", ("#0b5d32", "#1f9d55"), "#fbca54"),
    ("Finalists' Dinner awards (sample photo)", ("#5b0d0d", "#c10e0e"), "#fbca54"),
    ("CoCIS Football Tournament (sample photo)", ("#123c69", "#2f7ab8"), "#e8edf2"),
    ("Tech talks and workshops (sample photo)", ("#3f434b", "#6b7280"), "#fff2e1"),
]


def slide_placeholder(colours: tuple[str, str], light: str, seed: int) -> ContentFile:
    w, h = 1600, 900
    image = Image.new("RGB", (w, h), colours[0])
    draw = ImageDraw.Draw(image)
    top, bottom = Image.new("RGB", (1, 1), colours[0]), Image.new("RGB", (1, 1), colours[1])
    a, b = top.getpixel((0, 0)), bottom.getpixel((0, 0))
    for x in range(w):  # left-to-right gradient
        t = x / w
        draw.line([(x, 0), (x, h)], fill=tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3)))
    shapes = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shapes)
    for i in range(7):  # soft "bokeh" circles, placed differently per slide
        r = 90 + ((seed * 37 + i * 53) % 160)
        cx, cy = (seed * 211 + i * 263) % w, (seed * 97 + i * 151) % h
        sd.ellipse([cx - r, cy - r, cx + r, cy + r], fill=light + "33")
    image.paste(
        shapes.filter(ImageFilter.GaussianBlur(24)),
        (0, 0),
        shapes.filter(ImageFilter.GaussianBlur(24)),
    )
    ImageDraw.Draw(image).text((w - 420, h - 70), "Sample photo", fill="white", font_size=40)
    buf = io.BytesIO()
    image.save(buf, "JPEG", quality=78)
    return ContentFile(buf.getvalue(), name=f"slide-{seed}.jpg")


def seed_hero_slides(stdout=None) -> None:
    if HeroSlide.objects.exists():
        return
    for order, (caption, colours, light) in enumerate(SLIDES, start=1):
        HeroSlide.objects.create(
            image=slide_placeholder(colours, light, order),
            alt_text=f"Placeholder image in soft colours for {caption.split(' (')[0]}",
            caption=caption,
            order=order,
        )
    if stdout:
        stdout.write(f"  Home slideshow: {len(SLIDES)} placeholder photos (replace in the admin)")
