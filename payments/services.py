"""Confirm donation payments from providers and record offline payments (donations and
sponsorships). Ticket money is handled by the ticketing partner (ticketing app), not here.
Idempotent throughout."""

from __future__ import annotations

from typing import Any

from django.db import IntegrityError, transaction
from django.utils import timezone

from core.audit import audit
from core.emails import queue_email

from .models import Donation, OfflinePayment, Payment
from .providers.base import VerifyResult


class PurchaseError(Exception):
    """A payment can't be taken or recorded; the message is shown to the user."""


def _payable(reference: str) -> Donation | None:
    return Donation.objects.filter(reference=reference).first()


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
                donation=payable,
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


def _remaining(payment: OfflinePayment) -> int | None:
    """How much is still owed on the payment's target (None = no limit)."""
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


@transaction.atomic
def record_offline_payment(
    *,
    actor: Any,
    amount_ugx: int,
    method: str,
    note: str = "",
    donation: Donation | None = None,
    sponsorship: Any = None,
    reference: str = "",
    received_on: Any = None,
) -> OfflinePayment:
    """Treasurer records money received by hand for a donation or a sponsorship. It counts
    exactly like an online payment. Above SiteSettings.second_approval_threshold_ugx it waits for a
    second Treasurer or the Super-admin (approve_offline_payment) before it counts."""
    from core.models import SiteSettings

    today = timezone.localdate()
    received_on = received_on or today
    if received_on > today:
        raise PaymentRuleError("The date received can't be in the future.")
    if donation is not None:
        donation = Donation.objects.select_for_update().get(pk=donation.pk)
    if sponsorship is not None:
        sponsorship = type(sponsorship).objects.select_for_update().get(pk=sponsorship.pk)
    payment = OfflinePayment(
        donation=donation,
        sponsorship=sponsorship,
        amount_ugx=amount_ugx,
        method=method,
        reference=reference.strip(),
        received_on=received_on,
        note=note,
        recorded_by=actor,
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
    if payment.donation_id:
        return payment.donation.reference
    return f"sponsorship {payment.sponsorship}"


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
    are never deleted."""
    reason = (reason or "").strip()
    if not reason:
        raise PaymentRuleError("Give a reason for the correction.")
    payment = OfflinePayment.objects.select_for_update().get(pk=payment.pk)
    if payment.status not in (
        OfflinePayment.Status.COUNTED,
        OfflinePayment.Status.PENDING_APPROVAL,
    ):
        raise PaymentRuleError("This payment has already been reversed.")
    if payment.donation_id and payment.donation.status == Donation.Status.PAID:
        raise PaymentRuleError("This donation is marked received: it can't be reversed here.")
    old = payment.status
    reversal = OfflinePayment.objects.create(
        donation_id=payment.donation_id,
        sponsorship_id=payment.sponsorship_id,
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
    if payment.donation_id:
        donation = payment.donation
        if donation.offline_payments.counted().total() >= donation.amount_ugx:
            mark_donation_paid(donation, actor=actor, reason=f"offline payment ({method})")
    if payment.sponsorship_id:
        _sync_sponsorship(payment.sponsorship, actor)
