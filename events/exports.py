"""Per-event CSV (FR-09): attendees (RSVPs and the ticketing partner's buyers). Organisers of
the event, the Treasurer and the Super-admin only (can_view_attendees). Ticket sales and money
have their own export on the Ticketing pages."""

from __future__ import annotations

from django.http import HttpResponse

from core.csvexport import csv_response

from .models import Event


def attendees_csv(event: Event) -> HttpResponse:
    from ticketing.models import PartnerSale
    from ticketing.services import LIVE

    rows = [
        ("RSVP", r.name, r.email, r.reg_number, "", "", r.attended, r.created_at)
        for r in event.rsvps.all()
    ]
    sales = PartnerSale.counted.filter(link__event=event, status__in=LIVE).order_by("created_at")
    rows += [
        (
            "Ticket",
            s.buyer_name,
            s.buyer_email,
            s.reg_number,
            s.ticket_type,
            s.quantity,
            s.get_status_display(),
            s.created_at,
        )
        for s in sales
    ]
    header = [
        "source",
        "name",
        "email",
        "reg_number",
        "ticket_type",
        "seats",
        "attended_or_payment",
        "registered_at",
    ]
    return csv_response(f"{event.slug}-attendees.csv", header, rows)
