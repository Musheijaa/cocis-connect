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


class PaymentRuleError(PurchaseError):
    """A Treasurer entry broke a money rule (minimum, overpayment, approval, reversal)."""


def treasurer_emails() -> list[str]:
    from django.contrib.auth import get_user_model

    from accounts.roles import Role

    User = get_user_model()
    return sorted(
        User.objects.filter(groups__name=Role.TREASURER.value, is_active=True).values_list(
            "email", flat=True
        )
    )


def _second_approver_emails(recorder: Any) -> list[str]:
    from django.contrib.auth import get_user_model
    from django.db.models import Q

    from accounts.roles import Role

    User = get_user_model()
    approvers = User.objects.filter(
        Q(groups__name=Role.TREASURER.value) | Q(is_superuser=True), is_active=True
    ).exclude(pk=recorder.pk)
    return sorted(set(approvers.values_list("email", flat=True)))


def order_balance(order: Order) -> int:
    return max(order.total_ugx - order.offline_payments.counted().total(), 0)


def order_minimum(order: Order) -> int:
    """Smallest part-payment for an order: each ticket's minimum installment, added up."""
    return sum(
        line.ticket_type.min_installment_ugx for line in order.lines.select_related("ticket_type")
    )


def _remaining(payment: OfflinePayment) -> int | None:
    """How much is still owed on the payment's target (None = no limit)."""
    if payment.order_id:
        return order_balance(payment.order)
    if payment.donation_id:
        return max(
            payment.donation.amount_ugx - payment.donation.offline_payments.counted().total(), 0
        )
    if payment.sponsorship_id and payment.sponsorship.amount_ugx:
        return max(
            payment.sponsorship.amount_ugx - payment.sponsorship.payments.counted().total(), 0
        )
    return None


def _check_amount(payment: OfflinePayment) -> None:
    remaining = _remaining(payment)
    amount = payment.amount_ugx
    if remaining is not None:
        if remaining == 0:
            raise PaymentRuleError("Nothing is owed on this any more.")
        if amount > remaining:
            raise PaymentRuleError(
                f"UGX {amount:,} is more than the UGX {remaining:,} still owed. "
                "Record the balance only."
            )
    if payment.order_id:
        minimum = order_minimum(payment.order)
        if amount < minimum and amount != remaining:
            raise PaymentRuleError(
                f"The smallest part-payment for this order is UGX {minimum:,}, unless the "
                "payment clears the balance."
            )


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
    sponsorship: Any = None,
    reference: str = "",
    received_on: Any = None,
    allow_oversell: bool = False,
) -> OfflinePayment:
    """Treasurer records money received by hand. It counts exactly like an online payment: the
    balance, reveal stage, receipt and contribution total update, and the full ticket is issued
    when nothing is left to pay. Above SiteSettings.second_approval_threshold_ugx it waits for a
    second Treasurer or the Super-admin (approve_offline_payment) before it counts."""
    from core.models import SiteSettings

    today = timezone.localdate()
    received_on = received_on or today
    if received_on > today:
        raise PaymentRuleError("The date received can't be in the future.")
    if order is not None:
        order = Order.objects.select_for_update().get(pk=order.pk)
        if order.status in (Order.Status.PAID, Order.Status.REFUNDED):
            raise PurchaseError(
                f"Order {order.reference} is already {order.get_status_display().lower()}."
            )
        if (order.status == Order.Status.CANCELLED or order.is_expired) and not allow_oversell:
            _check_stock_for_late_order(order)
    if donation is not None:
        donation = Donation.objects.select_for_update().get(pk=donation.pk)
    if sponsorship is not None:
        sponsorship = type(sponsorship).objects.select_for_update().get(pk=sponsorship.pk)
    payment = OfflinePayment(
        order=order,
        donation=donation,
        roster_entry=roster_entry,
        sponsorship=sponsorship,
        amount_ugx=amount_ugx,
        method=method,
        reference=reference.strip(),
        received_on=received_on,
        note=note,
        recorded_by=actor,
        event=order.event if order else (roster_entry.event if roster_entry else None),
    )
    payment.full_clean()
    _check_amount(payment)
    needs_approval = amount_ugx > SiteSettings.load().second_approval_threshold_ugx
    if needs_approval:
        payment.status = OfflinePayment.Status.PENDING_APPROVAL
    payment.save()
    audit(
        actor,
        "offline_payment.recorded",
        payment,
        changes={
            "amount_ugx": amount_ugx,
            "method": method,
            "reference": payment.reference,
            "received_on": str(received_on),
            "note": note,
            "status": payment.status,
            "for": _target_label(payment),
        },
    )
    if needs_approval:
        _ask_for_second_approval(payment)
    else:
        _apply(payment, actor)
    return payment


def _target_label(payment: OfflinePayment) -> str:
    if payment.order_id:
        return payment.order.reference
    if payment.donation_id:
        return payment.donation.reference
    if payment.sponsorship_id:
        return f"sponsorship {payment.sponsorship}"
    return str(payment.roster_entry)


def _ask_for_second_approval(payment: OfflinePayment) -> None:
    from django.conf import settings
    from django.urls import reverse

    to = _second_approver_emails(payment.recorded_by)
    if to:
        queue_email(
            to,
            f"Second approval needed: UGX {payment.amount_ugx:,} ({_target_label(payment)})",
            "payments/emails/second_approval",
            {
                "payment": payment,
                "label": _target_label(payment),
                "url": (settings.ADMIN_SITE_URL or settings.SITE_URL)
                + reverse("finance:approvals"),
            },
        )


def can_second_approve(user: Any, payment: OfflinePayment) -> bool:
    """A different Treasurer, or the Super-admin (decision 2026-12-10); never the recorder."""
    from accounts.roles import Role, has_role, is_super_admin

    if not (getattr(user, "is_authenticated", False) and user.is_active):
        return False
    if payment.recorded_by_id == user.pk:
        return False
    return has_role(user, Role.TREASURER) or is_super_admin(user)


@transaction.atomic
def approve_offline_payment(payment: OfflinePayment, actor: Any) -> OfflinePayment:
    payment = OfflinePayment.objects.select_for_update().get(pk=payment.pk)
    if payment.status != OfflinePayment.Status.PENDING_APPROVAL:
        raise PaymentRuleError("This payment isn't waiting for approval.")
    if not can_second_approve(actor, payment):
        raise PaymentRuleError("A different Treasurer or the Super-admin must approve this.")
    if payment.order_id:
        order = Order.objects.select_for_update().get(pk=payment.order_id)
        if order.status in (Order.Status.PAID, Order.Status.REFUNDED):
            raise PaymentRuleError(
                f"Order {order.reference} is already {order.get_status_display().lower()}."
            )
    _check_amount(payment)  # the balance may have changed since it was recorded
    payment.status = OfflinePayment.Status.COUNTED
    payment.approved_by = actor
    payment.approved_at = timezone.now()
    payment.save(update_fields=["status", "approved_by", "approved_at", "updated_at"])
    audit(
        actor,
        "offline_payment.approved",
        payment,
        changes={"status": ["pending_approval", "counted"], "amount_ugx": payment.amount_ugx},
    )
    _apply(payment, actor)
    return payment


@transaction.atomic
def reverse_offline_payment(payment: OfflinePayment, actor: Any, reason: str) -> OfflinePayment:
    """A correction: a new reversing entry with a reason; the original stops counting. Payments
    are never deleted. A fully paid order or donation is refunded instead (tickets voided)."""
    reason = (reason or "").strip()
    if not reason:
        raise PaymentRuleError("Give a reason for the correction.")
    payment = OfflinePayment.objects.select_for_update().get(pk=payment.pk)
    if payment.status not in (
        OfflinePayment.Status.COUNTED,
        OfflinePayment.Status.PENDING_APPROVAL,
    ):
        raise PaymentRuleError("This payment has already been reversed.")
    if payment.order_id:
        order = Order.objects.select_for_update().get(pk=payment.order_id)
        if order.status == Order.Status.PAID:
            raise PaymentRuleError(
                f"Order {order.reference} is fully paid and its tickets are issued: refund the "
                "order instead."
            )
    if payment.donation_id and payment.donation.status == Donation.Status.PAID:
        raise PaymentRuleError("This donation is marked received: it can't be reversed here.")
    old = payment.status
    reversal = OfflinePayment.objects.create(
        order_id=payment.order_id,
        donation_id=payment.donation_id,
        roster_entry_id=payment.roster_entry_id,
        sponsorship_id=payment.sponsorship_id,
        event_id=payment.event_id,
        amount_ugx=payment.amount_ugx,
        method=payment.method,
        reference=payment.reference,
        received_on=timezone.localdate(),
        recorded_by=actor,
        status=OfflinePayment.Status.REVERSAL,
        reverses=payment,
        reason=reason,
        note=f"Reverses payment #{payment.pk}",
    )
    payment.status = OfflinePayment.Status.REVERSED
    payment.save(update_fields=["status", "updated_at"])
    audit(
        actor,
        "offline_payment.reversed",
        payment,
        changes={"status": [old, "reversed"], "reason": reason, "reversal_id": reversal.pk},
    )
    if old == OfflinePayment.Status.COUNTED:
        _after_reversal(payment, actor)
    return reversal


def _after_reversal(payment: OfflinePayment, actor: Any) -> None:
    if payment.order_id:
        order = Order.objects.get(pk=payment.order_id)
        received = order.offline_payments.counted().total()
        if order.deposit_paid_at and received < order.deposit_ugx:
            order.deposit_paid_at = None
            order.save(update_fields=["deposit_paid_at", "updated_at"])
            audit(actor, "order.deposit_withdrawn", order, changes={"received_ugx": received})
    if payment.sponsorship_id:
        _sync_sponsorship(payment.sponsorship, actor)


def _sync_sponsorship(sponsorship: Any, actor: Any) -> None:
    """Paid in full → paid; part-paid or less after a correction → pledged."""
    paid = sponsorship.payments.counted().total()
    S = type(sponsorship).Status
    new = sponsorship.status
    if sponsorship.amount_ugx and paid >= sponsorship.amount_ugx:
        new = S.PAID
    elif (
        sponsorship.status == S.PAID
        and paid < sponsorship.amount_ugx
        or sponsorship.status == S.ENQUIRY
        and paid
    ):
        new = S.PLEDGED
    if new != sponsorship.status:
        old = sponsorship.status
        sponsorship.status = new
        sponsorship.save(update_fields=["status", "updated_at"])
        audit(
            actor,
            "sponsorship.status",
            sponsorship,
            changes={"status": [old, new], "paid_ugx": paid},
        )


def _apply(payment: OfflinePayment, actor: Any) -> None:
    """Effects of a payment that now counts (same as an online payment)."""
    method = payment.method
    if payment.order_id:
        order = Order.objects.get(pk=payment.order_id)
        received = order.offline_payments.counted().total()
        if received >= order.total_ugx:
            mark_order_paid(order, actor=actor, reason=f"offline payment ({method})")
        elif order.pay_in_installments:
            _installment_received(order, received, actor)
        else:
            queue_email(
                order.email,
                f"Payment received: {order.event.title} ({order.reference})",
                "payments/emails/part_payment_received",
                {
                    "order": order,
                    "payment": payment,
                    "received": received,
                    "balance": order.total_ugx - received,
                },
            )
    if payment.donation_id:
        donation = payment.donation
        if donation.offline_payments.counted().total() >= donation.amount_ugx:
            mark_donation_paid(donation, actor=actor, reason=f"offline payment ({method})")
    if payment.sponsorship_id:
        _sync_sponsorship(payment.sponsorship, actor)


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
