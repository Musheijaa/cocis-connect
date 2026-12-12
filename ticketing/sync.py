"""Pull the Dinner's orders from Custospark Events (https://events.custospark.com/developers).

Custospark has no webhooks: the documented way to learn about payments is to read the orders.
`sync_link` pages through GET /orders?event_slug=... and stores each order as a PartnerSale.
It is idempotent and safe to run as often as the rate limit allows (120 requests a minute);
cron-loop.sh runs it every 15 minutes and the Treasurer has a "Sync now" button.

Money: Custospark sends decimal strings ("105000.00"). We keep whole UGX. The committee is due
the ticket value (subtotal) less any fee the organiser absorbs; the fee the buyer pays on top is
the partner's and is stored apart (fee_ugx), never in the contribution.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

import httpx
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import PartnerSale, TicketingLink

PAGE_SIZE = 100
MAX_PAGES = 50  # 5,000 orders: far beyond one Dinner; stops a runaway loop

STATUS = {
    "PENDING": PartnerSale.Status.PENDING,
    "PAID": PartnerSale.Status.PAID,
    "CANCELLED": PartnerSale.Status.CANCELLED,
    "EXPIRED": PartnerSale.Status.CANCELLED,
    "REFUNDED": PartnerSale.Status.REFUNDED,
}
CLOSED_UNPAID = {"CANCELLED", "EXPIRED"}


class CustosparkError(Exception):
    """A plain-language reason the sync could not run, shown to the Treasurer."""


@dataclass
class SyncResult:
    created: int = 0
    updated: int = 0
    unchanged: int = 0

    def __str__(self) -> str:
        return f"{self.created} new, {self.updated} updated, {self.unchanged} unchanged"


def is_configured() -> bool:
    return bool(settings.CUSTOSPARK_API_KEY)


def _client() -> httpx.Client:
    return httpx.Client(
        base_url=settings.CUSTOSPARK_API_URL,
        headers={
            "Authorization": f"Bearer {settings.CUSTOSPARK_API_KEY}",
            "Accept": "application/json",
        },
        timeout=20,
    )


def _get(client: httpx.Client, path: str, params: dict[str, Any] | None = None) -> dict:
    try:
        r = client.get(path, params=params)
    except httpx.HTTPError:
        raise CustosparkError("Could not reach Custospark. Try again in a few minutes.") from None
    if r.status_code == 401:
        raise CustosparkError("Custospark refused the API key (401). Check CUSTOSPARK_API_KEY.")
    if r.status_code == 403:
        raise CustosparkError(
            "The API key's account lacks permission (403): it needs events and orders access."
        )
    if r.status_code == 404:
        raise CustosparkError("Custospark has no event with this slug (404). Check the slug.")
    if r.status_code == 429:
        raise CustosparkError("Custospark's rate limit was reached (429). Try again in a minute.")
    if r.status_code >= 400:
        raise CustosparkError(f"Custospark answered {r.status_code}. Try again later.")
    try:
        data = r.json()
    except ValueError:
        raise CustosparkError("Custospark sent a reply that is not JSON.") from None
    if not isinstance(data, dict):
        raise CustosparkError("Custospark sent an unexpected reply.")
    return data


def ugx(value: Any) -> int:
    """'105000.00' -> 105000. Rounds half up; blanks and junk are 0."""
    try:
        return max(int(Decimal(str(value or "0")).quantize(Decimal("1"), ROUND_HALF_UP)), 0)
    except (InvalidOperation, ValueError):
        return 0


def _when(*values: Any) -> datetime:
    for v in values:
        when = parse_datetime(str(v)) if v else None
        if when is not None:
            return when if timezone.is_aware(when) else timezone.make_aware(when)
    return timezone.now()


def ticket_type_names(client: httpx.Client, event_slug: str) -> dict[Any, str]:
    event = _get(client, f"/events/{event_slug}").get("data") or {}
    names: dict[Any, str] = {}
    for t in event.get("ticket_types") or []:
        name = str(t.get("name") or t.get("code") or "Ticket")
        for key in (t.get("id"), t.get("code")):
            if key is not None:
                names[key] = name
    return names


def iter_orders(client: httpx.Client, event_slug: str) -> Iterator[dict]:
    for page in range(1, MAX_PAGES + 1):
        data = _get(
            client, "/orders", {"event_slug": event_slug, "per_page": PAGE_SIZE, "page": page}
        )
        yield from (o for o in data.get("data") or [] if isinstance(o, dict))
        meta = data.get("meta") or {}
        if page >= int(meta.get("last_page") or 1):
            return


def fields_for(order: dict, names: dict[Any, str]) -> dict[str, Any]:
    """Our sale fields from one Custospark order."""
    status = STATUS.get(str(order.get("status", "")).upper(), PartnerSale.Status.PENDING)
    tickets = [i for i in order.get("items") or [] if str(i.get("kind", "TICKET")) == "TICKET"]
    types: list[str] = []
    for item in tickets:
        name = names.get(item.get("ticket_type_id")) or names.get(item.get("ticket_type_code"))
        name = name or str(item.get("ticket_type_name") or item.get("name") or "Ticket")
        if name not in types:
            types.append(name)
    due = max(ugx(order.get("subtotal")) - ugx(order.get("organizer_processing_fee")), 0)
    return {
        "status": status,
        "ticket_type": ", ".join(types)[:100],
        "quantity": max(sum(int(i.get("quantity") or 0) for i in tickets), 1),
        "total_ugx": due,
        "paid_ugx": due if status == PartnerSale.Status.PAID else 0,
        "fee_ugx": ugx(order.get("buyer_processing_fee")),
        "is_test": bool(order.get("is_test")) or str(order.get("mode", "")).upper() == "TEST",
        "buyer_name": str(order.get("buyer_name") or "")[:150],
        "buyer_email": str(order.get("buyer_email") or "")[:254],
        "buyer_phone": str(order.get("buyer_phone") or "")[:40],
        "partner_updated_at": _when(
            order.get("updated_at"), order.get("paid_at"), order.get("created_at")
        ),
        "raw": order,
    }


COMPARED = ("status", "ticket_type", "quantity", "total_ugx", "paid_ugx", "fee_ugx", "is_test",
            "buyer_name", "buyer_email", "buyer_phone")  # fmt: skip


def sync_link(link: TicketingLink, client: httpx.Client | None = None) -> SyncResult:
    """Store every order of this event. Orders that closed unpaid (expired or cancelled) are
    kept out unless we already list them: abandoned checkouts are not buyers."""
    if not is_configured():
        raise CustosparkError("No Custospark API key is set (CUSTOSPARK_API_KEY on Railway).")
    slug = link.partner_event_ref.strip()
    result = SyncResult()
    with client or _client() as c:
        names = ticket_type_names(c, slug)
        orders = list(iter_orders(c, slug))
    with transaction.atomic():
        for order in orders:
            ref = str(order.get("reference") or order.get("id") or "").strip()
            if not ref:
                continue
            fields = fields_for(order, names)
            sale = PartnerSale.objects.select_for_update().filter(external_id=ref).first()
            if sale is None:
                if str(order.get("status", "")).upper() in CLOSED_UNPAID:
                    continue
                PartnerSale.objects.create(link=link, external_id=ref, **fields)
                result.created += 1
            elif sale.link_id != link.pk or sale.is_instalments:
                continue  # another event's order, or a reference we did not issue
            elif any(getattr(sale, f) != fields[f] for f in COMPARED):
                for f, v in fields.items():
                    setattr(sale, f, v)
                sale.save()
                result.updated += 1
            else:
                result.unchanged += 1
        TicketingLink.objects.filter(pk=link.pk).update(last_sync_at=timezone.now())
    return result
