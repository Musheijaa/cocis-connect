from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.utils import timezone

from events.tests.factories import make_event
from tickets.models import TicketType
from tickets.services import LineRequest, create_order

BUYER = {"name": "Grace Auma", "email": "grace@example.com", "phone": "0770000000"}


def make_ticket_type(event, **fields: Any) -> TicketType:
    now = timezone.now()
    defaults = {
        "name": "Standard",
        "price_ugx": 50_000,
        "sales_start": now - timedelta(days=1),
        "sales_end": event.starts_at,
        "max_per_order": 10,
    }
    defaults.update(fields)
    return TicketType.objects.create(event=event, **defaults)


def paid_event(owner, **fields: Any):
    return make_event(owner, is_paid=True, **fields)


def order_for(
    event,
    tt: TicketType,
    n: int = 1,
    *,
    provider: str = "manual",
    online: bool = False,
    regs: list[str] | None = None,
    buyer: dict | None = None,
):
    lines = [LineRequest(tt.pk, f"Holder {i + 1}", (regs or [""] * n)[i]) for i in range(n)]
    return create_order(
        event, buyer or BUYER, lines, provider_name=provider, provider_is_online=online
    )
