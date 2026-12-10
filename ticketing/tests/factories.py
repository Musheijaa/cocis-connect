"""Test helpers: an event sold by the ticketing partner, and the sales they report."""

from __future__ import annotations

from typing import Any

from django.utils import timezone

from events.tests.factories import make_event
from ticketing.models import PartnerSale, TicketingLink


def paid_event(owner, **fields: Any):
    return make_event(owner, is_paid=True, **fields)


def connect(event, ref: str | None = None) -> TicketingLink:
    link, _ = TicketingLink.objects.get_or_create(
        event=event,
        defaults={
            "partner_event_ref": ref or f"EVT-{event.pk}",
            "link_url": "https://tickets.example/e",
        },
    )
    return link


_n = [0]


def sale(
    event,
    *,
    quantity: int = 1,
    price_ugx: int = 50_000,
    paid_ugx: int | None = None,
    status: str = PartnerSale.Status.PAID,
    ticket_type: str = "Guest",
    buyer_name: str = "Grace Buyer",
    buyer_email: str = "grace@example.com",
    reg_number: str = "",
) -> PartnerSale:
    _n[0] += 1
    total = price_ugx * quantity
    return PartnerSale.objects.create(
        link=connect(event),
        external_id=f"S-{_n[0]}",
        status=status,
        ticket_type=ticket_type,
        quantity=quantity,
        total_ugx=total,
        paid_ugx=total if paid_ugx is None else paid_ugx,
        buyer_name=buyer_name,
        buyer_email=buyer_email,
        buyer_phone="0700000000",
        reg_number=reg_number,
        partner_updated_at=timezone.now(),
    )
