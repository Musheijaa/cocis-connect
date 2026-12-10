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


MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
# PDF actions that run code or open other programs: refused, the file is shared with students.
UNSAFE_PDF_MARKERS = (b"/JavaScript", b"/JS", b"/Launch", b"/EmbeddedFile", b"/RichMedia")


def validate_pdf_upload(file: File) -> None:
    """Documents for students (Student Hub): PDF only, under 10 MB, with no scripts."""
    if file.size and file.size > MAX_DOCUMENT_BYTES:
        raise ValidationError("Documents must be under 10 MB.")
    try:
        file.seek(0)
        data = file.read(MAX_DOCUMENT_BYTES + 1)
    finally:
        file.seek(0)
    if not data.startswith(b"%PDF-"):
        raise ValidationError("Upload a PDF document.")
    if any(marker in data for marker in UNSAFE_PDF_MARKERS):
        raise ValidationError(
            "This PDF contains scripts or embedded files, which aren't allowed. Save it again "
            "as a plain PDF (Print → Save as PDF) and upload that."
        )
