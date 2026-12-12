"""Test helpers: an event whose tickets are sold on the ticketing partner's page."""

from __future__ import annotations

from typing import Any

from events.tests.factories import make_event
from ticketing.models import TicketingLink

TICKET_PAGE = "https://tickets.example/e"


def paid_event(owner, **fields: Any):
    return make_event(owner, is_paid=True, **fields)


def connect(event, url: str = TICKET_PAGE) -> TicketingLink:
    link, _ = TicketingLink.objects.get_or_create(event=event, defaults={"link_url": url})
    return link
