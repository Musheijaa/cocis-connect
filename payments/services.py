"""Confirm payments from providers and record offline payments. Idempotent throughout."""

from __future__ import annotations

from typing import Any

from django.db import IntegrityError, transaction
from django.utils import timezone

from core.audit import audit
from core.emails import queue_email
from tickets.models import ContributionRoster, Order
from tickets.services import PurchaseError, mark_order_paid

from .models import Donation, OfflinePayment, Payment
from .providers.base import VerifyResult


def _payable(reference: str) -> Order | Donation | None:
    if reference.startswith("D-"):
        return Donation.objects.filter(reference=reference).first()
    return Order.objects.filter(reference=reference).first()


def confirm_payment(result: VerifyResult, *, provider: str, event_id: str = "") -> str:
    """Apply a verified provider result. Returns one of:
    'paid', 'already_paid', 'duplicate_event', 'not_successful', 'mismatch', 'unknown'."""
    try:
        with transaction.atomic():
            payable = _payable(result.reference)
            record = Payment.objects.create(
                provider=provider,
                provider_ref=result.provider_ref,
                provider_event_id=event_id or None,
                order=payable if isinstance(payable, Order) else None,
                donation=payable if isinstance(payable, Donation) else None,
                status=result.status or ("successful" if result.successful else "failed"),
                amount_ugx=max(result.amount_ugx, 0),
                currency=result.currency[:3],
                raw_payload=result.raw,
            )
    except IntegrityError:
        return "duplicate_event"  # the same webhook again: nothing to do
    if payable is None:
        return "unknown"
    if not result.successful:
        return "not_successful"
    if result.currency != "UGX" or result.amount_ugx != payable.amount_ugx:
        audit(
            None,
            "payment.mismatch",
            record,
            changes={
                "reference": result.reference,
                "expected_ugx": payable.amount_ugx,
                "got": f"{result.currency} {result.amount_ugx}",
            },
        )
        return "mismatch"
    if isinstance(payable, Order):
        changed = mark_order_paid(
            payable, actor=None, reason=f"verified by {provider}", provider_ref=result.provider_ref
        )
    else:
        changed = mark_donation_paid(
            payable, actor=None, reason=f"verified by {provider}", provider_ref=result.provider_ref
        )
    return "paid" if changed else "already_paid"


@transaction.atomic
def mark_donation_paid(
    donation: Donation, *, actor: Any, reason: str, provider_ref: str = ""
) -> bool:
    donation = Donation.objects.select_for_update().get(pk=donation.pk)
    if donation.status == Donation.Status.PAID:
        return False
    old = donation.status
    donation.status = Donation.Status.PAID
    donation.paid_at = timezone.now()
    if provider_ref:
        donation.provider_ref = provider_ref
    donation.save(update_fields=["status", "paid_at", "provider_ref", "updated_at"])
    audit(
        actor,
        "donation.paid",
        donation,
        changes={"status": [old, "paid"], "amount_ugx": donation.amount_ugx, "reason": reason},
    )
    queue_email(
        donation.email,
        f"Thank you for your donation ({donation.reference})",
        "payments/emails/donation_receipt",
        {"donation": donation},
    )
    return True


@transaction.atomic
def record_offline_payment(
    *,
    actor: Any,
    amount_ugx: int,
    method: str,
    note: str = "",
    order: Order | None = None,
    donation: Donation | None = None,
    roster_entry: ContributionRoster | None = None,
    allow_oversell: bool = False,
) -> OfflinePayment:
    """Treasurer records money received by hand. An order or donation is marked paid when the
    offline payments against it cover its total."""
    payment = OfflinePayment(
        order=order,
        donation=donation,
        roster_entry=roster_entry,
        amount_ugx=amount_ugx,
        method=method,
        note=note,
        recorded_by=actor,
        event=order.event if order else (roster_entry.event if roster_entry else None),
    )
    payment.full_clean()
    if order is not None:
        order = Order.objects.select_for_update().get(pk=order.pk)
        if order.status in (Order.Status.PAID, Order.Status.REFUNDED):
            raise PurchaseError(
                f"Order {order.reference} is already {order.get_status_display().lower()}."
            )
        if (order.status == Order.Status.CANCELLED or order.is_expired) and not allow_oversell:
            _check_stock_for_late_order(order)
    payment.save()
    audit(
        actor,
        "offline_payment.recorded",
        payment,
        changes={
            "amount_ugx": amount_ugx,
            "method": method,
            "note": note,
            "for": (
                order.reference
                if order
                else (donation.reference if donation else str(roster_entry))
            ),
        },
    )
    if order is not None:
        received = sum(order.offline_payments.values_list("amount_ugx", flat=True))
        if received >= order.total_ugx:
            mark_order_paid(order, actor=actor, reason=f"offline payment ({method})")
        elif order.pay_in_installments:
            _installment_received(order, received, actor)
    if donation is not None:
        received = sum(donation.offline_payments.values_list("amount_ugx", flat=True))
        if received >= donation.amount_ugx:
            mark_donation_paid(donation, actor=actor, reason=f"offline payment ({method})")
    return payment


def _installment_received(order: Order, received: int, actor: Any) -> None:
    """Part payment on an installment order: hold the seat once the deposit is in, and tell the
    buyer what is left to pay."""
    from django.utils import timezone

    from tickets.installments import reveal

    first_hold = order.deposit_paid_at is None and received >= order.deposit_ugx
    if first_hold:
        order.deposit_paid_at = timezone.now()
        order.save(update_fields=["deposit_paid_at", "updated_at"])
        audit(
            actor,
            "order.deposit_received",
            order,
            changes={"received_ugx": received, "deposit_ugx": order.deposit_ugx},
        )
    queue_email(
        order.email,
        f"Payment received: {order.event.title} ({order.reference})",
        "tickets/emails/installment_received",
        {
            "order": order,
            "received": received,
            "balance": order.total_ugx - received,
            "seat_held": order.deposit_paid_at is not None,
            "reveal": reveal(order, received),
        },
    )


def _check_stock_for_late_order(order: Order) -> None:
    """PLAN.md Q3: an expired manual order can still be paid if stock remains."""
    now = timezone.now()
    needed: dict[int, int] = {}
    for line in order.lines.all():
        needed[line.ticket_type_id] = needed.get(line.ticket_type_id, 0) + 1
    for line in order.lines.select_related("ticket_type").distinct():
        tt = line.ticket_type
        remaining = tt.remaining(now)
        if remaining is not None and remaining < needed[tt.pk]:
            raise PurchaseError(
                f"This order's hold expired and only {remaining} {tt.name} ticket(s) remain. "
                "Tick 'issue anyway' to confirm you accept the oversell."
            )
