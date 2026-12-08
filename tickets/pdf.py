"""PDF e-tickets: one A6-ish page per ticket, drawn with ReportLab (no system libraries)."""

from __future__ import annotations

import io

from django.utils import timezone
from reportlab.lib.pagesizes import A6
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from core.models import SiteSettings

from .models import Ticket
from .qr import qr_png


def _fit(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def tickets_pdf(tickets: list[Ticket]) -> bytes:
    buf = io.BytesIO()
    width, height = A6
    pdf = canvas.Canvas(buf, pagesize=A6)
    site_name = SiteSettings.load().site_name
    for ticket in tickets:
        event = ticket.ticket_type.event
        start = timezone.localtime(event.starts_at)
        pdf.setTitle(f"Tickets – {event.title}")
        pdf.setFont("Helvetica", 8)
        pdf.drawString(8 * mm, height - 10 * mm, site_name)
        pdf.setFont("Helvetica-Bold", 12)
        pdf.drawString(8 * mm, height - 17 * mm, _fit(event.title, 40))
        pdf.setFont("Helvetica", 9)
        pdf.drawString(8 * mm, height - 23 * mm, f"{start:%a %d %b %Y, %H:%M} EAT")
        pdf.drawString(8 * mm, height - 28 * mm, _fit(event.venue, 55))
        pdf.setFont("Helvetica-Bold", 10)
        pdf.drawString(8 * mm, height - 36 * mm, _fit(ticket.holder_name, 45))
        pdf.setFont("Helvetica", 9)
        pdf.drawString(
            8 * mm,
            height - 41 * mm,
            ticket.ticket_type.name + (f" · {ticket.reg_number}" if ticket.reg_number else ""),
        )
        size = 60 * mm
        pdf.drawImage(
            ImageReader(io.BytesIO(qr_png(ticket))), (width - size) / 2, 18 * mm, size, size
        )
        pdf.setFont("Courier-Bold", 12)
        pdf.drawCentredString(width / 2, 12 * mm, ticket.code)
        pdf.setFont("Helvetica", 7)
        pdf.drawCentredString(
            width / 2, 7 * mm, f"Order {ticket.order.reference} · show this QR code at the door"
        )
        pdf.showPage()
    pdf.save()
    return buf.getvalue()
