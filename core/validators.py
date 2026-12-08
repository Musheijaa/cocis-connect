"""Upload validation: images only, under 5 MB (NFR-05)."""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files import File
from PIL import Image, UnidentifiedImageError

ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP", "GIF"}


def validate_image_upload(file: File) -> None:
    if file.size and file.size > settings.MAX_UPLOAD_BYTES:
        raise ValidationError("Images must be under 5 MB.")
    try:
        file.seek(0)
        with Image.open(file) as img:
            fmt = img.format
            img.verify()
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise ValidationError("Upload a valid image (JPEG, PNG, WebP or GIF).") from exc
    finally:
        file.seek(0)
    if fmt not in ALLOWED_IMAGE_FORMATS:
        raise ValidationError("Upload a JPEG, PNG, WebP or GIF image.")
