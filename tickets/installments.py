"""Installment orders (Dinner): the ticket reveal, "I've paid" notices and reminders.

User decisions (Dec 2026, PLAN.md):
- The e-ticket is revealed in stages as money is confirmed: the deposit shows the header,
  25% the names, 50% the details, 75% a blurred QR, and 100% the real QR to download.
  Tickets (and QR codes) only exist once the total is paid; before that nothing secret is sent.
- Buyers report payments (amount + transaction ID); only the Treasurer's confirmation counts.
- Reminders: the deposit a day before the hold ends; the balance 14/7/3/1 days before its date
  (settings), a nudge every 30 days while the date is further away, and once when overdue.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from core.audit import audit
from core.emails import queue_email

from .models import Order, PaymentNotice, ReminderLog

# (key, label, share of the total needed). The header needs the deposit instead.
BANDS: list[tuple[str, str, int]] = [
    ("header", "the event and date", 0),
    ("names", "your names", 25),
    ("details", "your seat details", 50),
    ("qr", "a preview of your QR code", 75),
]


@dataclass(frozen=True)
class Band:
    key: str
    label: str
    unlocked: bool
    needed_ugx: int  # more money (confirmed) needed to unlock it; 0 once unlocked


@dataclass(frozen=True)
class Reveal:
    received_ugx: int
    total_ugx: int
    percent: int
    bands: list[Band]
    complete: bool

    def band(self, key: str) -> Band:
        return next(b for b in self.bands if b.key == key)

    @property
    def unlocked_count(self) -> int:
        return sum(b.unlocked for b in self.bands) + self.complete

    @property
    def next_band(self) -> Band | None:
        return next((b for b in self.bands if not b.unlocked), None)

    @property
    def newest_key(self) -> str:
        """The band unlocked last, which plays the reveal animation."""
        if self.complete:
            return "full"
        unlocked = [b.key for b in self.bands if b.unlocked]
        return unlocked[-1] if unlocked else ""


def _threshold(order: Order, share: int) -> int:
    return order.deposit_ugx if share == 0 else math.ceil(order.total_ugx * share / 100)


def reveal(order: Order, received: int | None = None) -> Reveal:
    received = order.amount_received_ugx if received is None else received
    total = order.total_ugx or 1
    complete = order.status == Order.Status.PAID or received >= order.total_ugx
    bands = []
    for key, label, share in BANDS:
        need = 0 if complete else max(_threshold(order, share) - received, 0)
        bands.append(Band(key, label, need == 0, need))
    return Reveal(
        received_ugx=received,
        total_ugx=order.total_ugx,
        percent=100 if complete else min(int(received * 100 / total), 99),
        bands=bands,
        complete=complete,
    )


def pending_reported_ugx(order: Order) -> int:
    return (
        order.payment_notices.filter(status=PaymentNotice.Status.PENDING).aggregate(
            t=Sum("amount_ugx")
        )["t"]
        or 0
    )


def still_to_report_ugx(order: Order) -> int:
    """Balance not yet covered by confirmed money or payments waiting for the Treasurer."""
    return max(order.balance_ugx - pending_reported_ugx(order), 0)


def suggested_amounts(order: Order) -> list[tuple[int, str]]:
    """Amount choices for the "I've paid" form: deposit, the next reveal, and everything left."""
    expected = order.amount_received_ugx + pending_reported_ugx(order)
    left = max(order.total_ugx - expected, 0)
    if not left:
        return []
    options: dict[int, str] = {}
    if order.deposit_paid_at is None and expected < order.deposit_ugx:
        options[order.deposit_ugx - expected] = "the deposit: holds your place"
    for _key, label, share in BANDS[1:]:
        need = _threshold(order, share) - expected
        if 0 < need < left:
            options.setdefault(need, f"reveals {label}")
            break
    options.setdefault(left, "everything left: unlocks your QR code")
    return sorted(options.items())


@transaction.atomic
def report_payment(
    order: Order, *, amount_ugx: int, method: str, transaction_ref: str
) -> PaymentNotice:
    from sponsors.services import committee_emails

    notice = PaymentNotice.objects.create(
        order=order, amount_ugx=amount_ugx, method=method, transaction_ref=transaction_ref.strip()
    )
    audit(
        None,
        "payment_notice.reported",
        notice,
        changes={"order": order.reference, "amount_ugx": amount_ugx, "method": method},
    )
    queue_email(
        committee_emails(),
        f"Payment to confirm: {order.reference} ({order.event.title})",
        "tickets/emails/notice_to_treasurer",
        {"order": order, "notice": notice},
    )
    return notice


@transaction.atomic
def confirm_notice(notice: PaymentNotice, actor: Any, amount_ugx: int | None = None) -> bool:
    """Treasurer found the money: record it (which grows the reveal, or issues the tickets).
    Idempotent: False if the notice was already handled."""
    from payments.services import record_offline_payment

    notice = PaymentNotice.objects.select_for_update().select_related("order").get(pk=notice.pk)
    if notice.status != PaymentNotice.Status.PENDING:
        return False
    amount = amount_ugx or notice.amount_ugx
    payment = record_offline_payment(
        actor=actor,
        order=notice.order,
        amount_ugx=amount,
        method=notice.method,
        note=f"{notice.get_method_display()} ref {notice.transaction_ref} (reported by buyer)",
    )
    notice.status = PaymentNotice.Status.CONFIRMED
    notice.offline_payment = payment
    notice.handled_by, notice.handled_at = actor, timezone.now()
    notice.save()
    audit(
        actor,
        "payment_notice.confirmed",
        notice,
        changes={"reported_ugx": notice.amount_ugx, "confirmed_ugx": amount},
    )
    return True


@transaction.atomic
def reject_notice(notice: PaymentNotice, actor: Any, reason: str) -> bool:
    notice = PaymentNotice.objects.select_for_update().select_related("order").get(pk=notice.pk)
    if notice.status != PaymentNotice.Status.PENDING:
        return False
    notice.status = PaymentNotice.Status.REJECTED
    notice.reason = reason.strip()[:255]
    notice.handled_by, notice.handled_at = actor, timezone.now()
    notice.save()
    audit(actor, "payment_notice.rejected", notice, changes={"reason": notice.reason})
    queue_email(
        notice.order.email,
        f"We couldn't find your payment: {notice.order.reference}",
        "tickets/emails/notice_rejected",
        {"order": notice.order, "notice": notice},
    )
    return True


# --- Reminders -------------------------------------------------------------------------------


def _reminder_kind(order: Order, now: datetime) -> str | None:
    if order.deposit_paid_at is None:
        hold_left = order.expires_at - now
        return "deposit" if timedelta(0) < hold_left <= timedelta(hours=24) else None
    if not order.balance_due_at:
        return None
    left = order.balance_due_at - now
    if left <= timedelta(0):
        return "overdue"
    for days in sorted(settings.INSTALLMENT_REMINDER_DAYS):
        if left <= timedelta(days=days):
            return f"due-{days}d"
    every = settings.INSTALLMENT_NUDGE_EVERY_DAYS
    months = (now - order.created_at).days // every if every else 0
    return f"nudge-{months}" if months >= 1 else None


def send_installment_reminders(now: datetime | None = None) -> int:
    from payments.finance import next_allowed_send

    """Safe every 15 minutes: each (order, kind) is claimed before its email is queued."""
    now = now or timezone.now()
    orders = Order.objects.filter(
        pay_in_installments=True, status=Order.Status.PENDING, event__starts_at__gt=now
    ).select_related("event")
    sent = 0
    for order in orders:
        kind = _reminder_kind(order, now)
        if kind is None or (kind != "deposit" and not still_to_report_ugx(order)):
            continue
        try:
            with transaction.atomic():
                ReminderLog.objects.create(order=order, kind=kind)
        except IntegrityError:
            continue
        days_left = max((order.balance_due_at - now).days, 0) if order.balance_due_at else None
        subjects = {
            "deposit": f"Hold your place: pay the deposit for {order.event.title}",
            "overdue": f"Balance overdue: {order.event.title} ({order.reference})",
        }
        queue_email(
            order.email,
            subjects.get(kind, f"Reminder: {order.event.title} balance ({order.reference})"),
            "tickets/emails/installment_reminder",
            {
                "order": order,
                "kind": kind,
                "days_left": days_left,
                "reveal": reveal(order),
                "balance": order.balance_ugx,
            },
            # Quiet hours 21:00-07:00 EAT; the deposit reminder is time-critical (the hold
            # lapses), so it is never held back.
            send_after=None if kind == "deposit" else next_allowed_send(now),
        )
        if kind == "overdue":
            # The Treasurers get a copy of every overdue notice (TREASURER_PLAN.md).
            from payments.services import treasurer_emails

            if treasurers := treasurer_emails():
                queue_email(
                    treasurers,
                    f"Copy: balance overdue for {order.reference} ({order.event.title})",
                    "tickets/emails/installment_reminder",
                    {
                        "order": order,
                        "kind": kind,
                        "days_left": days_left,
                        "reveal": reveal(order),
                        "balance": order.balance_ugx,
                        "treasurer_copy": True,
                    },
                    send_after=next_allowed_send(now),
                )
        sent += 1
    return sent
