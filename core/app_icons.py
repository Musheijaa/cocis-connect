"""Home-screen app: the web manifest and its icons, so "Add to Home screen" shows the site as
an app with the University badge and the site's name.

The badge is never in the repo (seed.py), so icons are drawn at request time from the uploaded
SiteSettings.brand_logo; with branding off they show the site's monogram instead. Each icon is
cached until the badge or the settings change.
"""

from __future__ import annotations

import hashlib
import io
from typing import Any

from django.core.cache import cache
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.urls import reverse
from django.views.decorators.http import require_GET

from .branding import HEX_RE
from .models import SiteSettings

SIZES = (180, 192, 512)
DEFAULT_THEME = "#154229"  # brand-900 in input.css
# Share of the square the badge fills. Maskable icons are cropped to a circle by Android, so
# the badge must sit inside the middle 80%.
SCALE = {"any": 0.84, "maskable": 0.62}
MAX_AGE = 60 * 60 * 24


def theme_colour(site: SiteSettings) -> str:
    if site.branding_enabled and site.brand_dark and HEX_RE.match(site.brand_dark):
        return site.brand_dark
    return DEFAULT_THEME


def _version(site: SiteSettings) -> str:
    logo = site.brand_logo.name if site.show_brand_logo else ""
    raw = f"{logo}|{site.site_name}|{theme_colour(site)}|{site.updated_at.timestamp():.0f}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _draw(site: SiteSettings, size: int, purpose: str) -> bytes:
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    if site.show_brand_logo:
        canvas = Image.new("RGB", (size, size), "#ffffff")
        with site.brand_logo.open("rb") as f:
            badge = ImageOps.exif_transpose(Image.open(f)).convert("RGBA")
        box = round(size * SCALE[purpose])
        ratio = box / max(badge.size)  # fit the box, scaling up a small source file
        badge = badge.resize(
            (round(badge.width * ratio), round(badge.height * ratio)), Image.LANCZOS
        )
        canvas.paste(badge, ((size - badge.width) // 2, (size - badge.height) // 2), badge)
    else:
        canvas = Image.new("RGB", (size, size), theme_colour(site))
        draw = ImageDraw.Draw(canvas)
        font = ImageFont.load_default(size=round(size * SCALE[purpose] * 0.5))
        draw.text((size / 2, size / 2), site.monogram, fill="#ffffff", font=font, anchor="mm")
    out = io.BytesIO()
    canvas.save(out, "PNG", optimize=True)
    return out.getvalue()


@require_GET
def icon(request: HttpRequest, purpose: str, size: int) -> HttpResponse:
    if size not in SIZES or purpose not in SCALE:
        raise Http404
    site = SiteSettings.load()
    key = f"app-icon:{purpose}:{size}:{_version(site)}"
    data = cache.get(key)
    if data is None:
        data = _draw(site, size, purpose)
        cache.set(key, data, MAX_AGE)
    response = HttpResponse(data, content_type="image/png")
    response["Cache-Control"] = f"public, max-age={MAX_AGE}"
    return response


@require_GET
def manifest(request: HttpRequest) -> JsonResponse:
    site = SiteSettings.load()
    theme = theme_colour(site)
    icons: list[dict[str, Any]] = [
        {
            "src": reverse("core:app_icon", args=[purpose, size]),
            "sizes": f"{size}x{size}",
            "type": "image/png",
            "purpose": purpose,
        }
        for purpose in ("any", "maskable")
        for size in (192, 512)
    ]
    data = {
        "name": site.site_name,
        "short_name": site.site_name,
        "description": site.tagline,
        "id": "/",
        "start_url": "/?source=home-screen",
        "scope": "/",
        "display": "standalone",
        "background_color": "#ffffff",
        "theme_color": theme,
        "icons": icons,
    }
    response = JsonResponse(data, content_type="application/manifest+json")
    response["Cache-Control"] = f"public, max-age={MAX_AGE}"
    return response
