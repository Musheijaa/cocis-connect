"""QR codes for e-tickets. The QR holds the ticket URL, so any phone camera opens the ticket,
and the check-in scanner reads the code from the end of the URL."""

from __future__ import annotations

import io

import qrcode
import qrcode.image.svg
from django.conf import settings

from .models import Ticket


def ticket_url(ticket: Ticket) -> str:
    return settings.SITE_URL + ticket.get_absolute_url()


def qr_svg(ticket: Ticket) -> str:
    image = qrcode.make(
        ticket_url(ticket), image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2
    )
    return image.to_string(encoding="unicode")


def qr_png(ticket: Ticket, box_size: int = 8) -> bytes:
    qr = qrcode.QRCode(
        error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=box_size, border=2
    )
    qr.add_data(ticket_url(ticket))
    qr.make(fit=True)
    buf = io.BytesIO()
    qr.make_image(fill_color="black", back_color="white").save(buf, format="PNG")
    return buf.getvalue()
