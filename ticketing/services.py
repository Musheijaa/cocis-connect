"""Receiving the partner's sales, and the figures the Treasurer sees.

Webhook contract (docs/TICKETING_INTEGRATION.md):
  POST /api/ticketing/webhook/
  X-Ticketing-Timestamp: <unix seconds>
  X-Ticketing-Delivery:  <unique id of this delivery>
  X-Ticketing-Signature: sha256=<hex HMAC-SHA256 of "<timestamp>.<raw body>" with the secret>
  body: {"type": "sale.created" | "sale.updated", "sale": {...}}
"""

from __future__ import annotations

import hashlib
import hmac
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import PartnerSale, TicketingLink, WebhookReceipt


class WebhookError(Exception):
    """Rejected delivery: `status` is the HTTP status to answer with."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def sign(secret: str, timestamp: str, body: bytes) -> str:
    mac = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256)
    return "sha256=" + mac.hexdigest()


def verify_signature(headers: Any, body: bytes, now: float | None = None) -> None:
    secret = settings.TICKETING_WEBHOOK_SECRET
    if not secret:
        raise WebhookError("Ticketing webhook is not configured.", 503)
    timestamp = headers.get("X-Ticketing-Timestamp", "")
    signature = headers.get("X-Ticketing-Signature", "")
    if not timestamp.isdigit() or not signature:
        raise WebhookError("Missing signature.", 401)
    now = time.time() if now is None else now
    if abs(now - int(timestamp)) > settings.TICKETING_WEBHOOK_TOLERANCE_SECONDS:
        raise WebhookError("Stale or future timestamp.", 401)
    if not hmac.compare_digest(sign(secret, timestamp, body), signature):
        raise WebhookError("Bad signature.", 401)


def _int(value: Any, field: str) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise WebhookError(f"'{field}' must be a whole number.") from None
    if n < 0:
        raise WebhookError(f"'{field}' must not be negative.")
    return n


def _when(value: Any) -> datetime:
    when = parse_datetime(str(value or ""))
    if when is None:
        raise WebhookError("'updated_at' must be an ISO 8601 date and time.")
    if timezone.is_naive(when):
        raise WebhookError("'updated_at' must include a time zone.")
    return when


@transaction.atomic
def apply_delivery(delivery_id: str, payload: dict[str, Any]) -> tuple[str, PartnerSale | None]:
    """Store one sale. Returns ("applied" | "duplicate" | "stale", sale). Idempotent: the same
    delivery is applied once; an older update never overwrites a newer one."""
    if not delivery_id:
        raise WebhookError("Missing X-Ticketing-Delivery.")
    if payload.get("type") not in ("sale.created", "sale.updated"):
        raise WebhookError("Unknown 'type'.")
    sale = payload.get("sale")
    if not isinstance(sale, dict):
        raise WebhookError("Missing 'sale'.")
    if WebhookReceipt.objects.filter(delivery_id=delivery_id).exists():
        return "duplicate", PartnerSale.objects.filter(external_id=sale.get("id")).first()

    external_id = str(sale.get("id") or "").strip()
    if not external_id:
        raise WebhookError("Missing 'sale.id'.")
    link = TicketingLink.objects.filter(partner_event_ref=str(sale.get("event_ref", ""))).first()
    if link is None:
        raise WebhookError("Unknown 'sale.event_ref': connect the event first.", 422)
    status = sale.get("status")
    if status not in PartnerSale.Status.values:
        raise WebhookError("Unknown 'sale.status'.")
    if sale.get("currency", "UGX") != "UGX":
        raise WebhookError("Only UGX is accepted.")
    total, paid = _int(sale.get("total_ugx"), "total_ugx"), _int(sale.get("paid_ugx"), "paid_ugx")
    if paid > total and status != PartnerSale.Status.REFUNDED:
        raise WebhookError("'paid_ugx' is more than 'total_ugx'.")
    updated_at = _when(sale.get("updated_at"))
    buyer = sale.get("buyer") if isinstance(sale.get("buyer"), dict) else {}

    WebhookReceipt.objects.create(delivery_id=delivery_id)
    existing = PartnerSale.objects.select_for_update().filter(external_id=external_id).first()
    if existing and existing.partner_updated_at >= updated_at:
        return "stale", existing
    if existing and existing.link_id != link.pk:
        raise WebhookError("'sale.id' already belongs to another event.", 409)
    fields = {
        "link": link,
        "status": status,
        "ticket_type": str(sale.get("ticket_type") or "")[:100],
        "quantity": max(_int(sale.get("quantity", 1), "quantity"), 1),
        "total_ugx": total,
        "paid_ugx": paid,
        "buyer_name": str(buyer.get("name") or "")[:150],
        "buyer_email": str(buyer.get("email") or "")[:254],
        "buyer_phone": str(buyer.get("phone") or "")[:40],
        "reg_number": str(buyer.get("reg_number") or "")[:40],
        "partner_updated_at": updated_at,
        "raw": payload,
    }
    obj, _ = PartnerSale.objects.update_or_create(external_id=external_id, defaults=fields)
    TicketingLink.objects.filter(pk=link.pk).update(last_sync_at=timezone.now())
    return "applied", obj


# --- Figures ---------------------------------------------------------------------------------


@dataclass
class SalesSummary:
    seats: int  # tickets paid in full (by quantity)
    orders: int  # sales that are not refunded or cancelled
    received_ugx: int
    owed_ugx: int
    contribution_ugx: int
    target_ugx: int
    paid_count: int
    partial_count: int
    pending_count: int
    fees_ugx: int = 0  # processing fees buyers paid the partner on top; not ours

    @property
    def percent(self) -> int:
        return (
            min(round(self.contribution_ugx * 100 / self.target_ugx), 100) if self.target_ugx else 0
        )


LIVE = (PartnerSale.Status.PAID, PartnerSale.Status.PARTIAL, PartnerSale.Status.PENDING)


def summary(link: TicketingLink) -> SalesSummary:
    sales = list(PartnerSale.counted.filter(link=link, status__in=LIVE))
    received = sum(s.paid_ugx for s in sales)
    return SalesSummary(
        seats=sum(s.quantity for s in sales if s.status == PartnerSale.Status.PAID),
        orders=len(sales),
        received_ugx=received,
        owed_ugx=sum(s.owed_ugx for s in sales),
        contribution_ugx=sum(s.paid_ugx for s in sales if link.counts(s.ticket_type)),
        target_ugx=link.event.contribution_target_ugx or 0,
        paid_count=sum(1 for s in sales if s.status == PartnerSale.Status.PAID),
        partial_count=sum(1 for s in sales if s.status == PartnerSale.Status.PARTIAL),
        pending_count=sum(1 for s in sales if s.status == PartnerSale.Status.PENDING),
        fees_ugx=sum(s.fee_ugx for s in sales if s.status == PartnerSale.Status.PAID),
    )


def record_instalment(sale: PartnerSale, amount: int, method: str, received_on, note: str,
                      user) -> None:  # fmt: skip
    """Add a part-payment and recompute the sale: paid in full once the total is reached."""
    from .models import InstalmentPayment

    with transaction.atomic():
        sale = PartnerSale.objects.select_for_update().get(pk=sale.pk)
        InstalmentPayment.objects.create(sale=sale, amount_ugx=amount, method=method,
                                         received_on=received_on, note=note, recorded_by=user)  # fmt: skip
        sale.paid_ugx = sum(sale.instalments.values_list("amount_ugx", flat=True))
        sale.status = (
            PartnerSale.Status.PAID
            if sale.paid_ugx >= sale.total_ugx
            else PartnerSale.Status.PARTIAL
        )
        sale.partner_updated_at = timezone.now()
        sale.save()
