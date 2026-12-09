"""Responsive images (NFR-02): WebP renditions at fixed widths, stored next to the original.

A model keeps a JSON dict {width: storage_name} per image field, filled by make_renditions()
when the image changes. Templates use {% picture %} from core.templatetags.media.
"""

from __future__ import annotations

import io
import logging
from pathlib import PurePosixPath

from django.conf import settings
from django.core.files.base import ContentFile
from django.db.models.fields.files import FieldFile
from PIL import Image, ImageOps

logger = logging.getLogger(__name__)

RENDITION_WIDTHS: tuple[int, ...] = (480, 960, 1440)
RENDITION_QUALITY = 82
# Full-screen photos (home slideshow, series hero): big and sharp screens need wider copies at
# higher quality, or the browser stretches a small copy and the photo looks soft (Dec 2026).
# Phones still get the small copies: the browser picks by screen size (srcset).
HERO_WIDTHS: tuple[int, ...] = (480, 960, 1440, 1920, 2560)
HERO_QUALITY = 86


def make_renditions(
    field_file: FieldFile,
    widths: tuple[int, ...] = RENDITION_WIDTHS,
    quality: int = RENDITION_QUALITY,
) -> dict[str, str]:
    """Create WebP copies no wider than each width. Returns {str(width): name}."""
    if not field_file:
        return {}
    storage = field_file.storage
    stem = PurePosixPath(field_file.name).with_suffix("")
    out: dict[str, str] = {}
    try:
        field_file.open("rb")
        with Image.open(field_file) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
            for width in widths:
                copy = img.copy()
                if copy.width > width:
                    copy.thumbnail((width, width * 4), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                copy.save(buf, "WEBP", quality=quality, method=getattr(settings, "WEBP_METHOD", 4))
                name = storage.save(f"{stem}__w{width}.webp", ContentFile(buf.getvalue()))
                out[str(width)] = name
                if copy.width < width:
                    break  # larger renditions would be identical
    except (OSError, ValueError) as exc:
        logger.warning("Could not make renditions for %s: %s", field_file.name, exc)
        return {}
    finally:
        field_file.close()
    return out
