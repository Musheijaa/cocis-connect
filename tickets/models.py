"""Ticket types, orders and e-tickets (spec §8).

An Order holds one OrderLine per ticket requested (with the holder's name). Stock is held by
pending orders until `expires_at`. Tickets are issued only when the order is confirmed paid,
one per line (the OneToOne makes issuing idempotent).
"""

from __future__ import annotations

import secrets
from datetime import datetime

from django.conf import settings
from django.db import models
from django.db.models import Q, Sum
from django.urls import reverse
from django.utils import timezone

from core.models import TimeStampedModel
from events.models import Event

# No 0/O/1/I/L: codes are read aloud and typed at the door.
CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"


def random_code(length: int) -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(length))


class TicketType(TimeStampedModel):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="ticket_types")
    name = models.CharField(max_length=80)
    description = models.CharField(max_length=200, blank=True)
    price_ugx = models.PositiveBigIntegerField("price (UGX)", default=0)
    quantity_total = models.PositiveIntegerField(
        null=True, blank=True, help_text="Leave empty for unlimited."
    )
    sales_start = models.DateTimeField()
    sales_end = models.DateTimeField()
    max_per_order = models.PositiveSmallIntegerField(default=10)
    requires_reg_number = models.BooleanField(
        default=False, help_text="Each holder must give a registration number (e.g. Finalist)."
    )
    counts_toward_contribution = models.BooleanField(
        default=False, help_text="Paid tickets add to the event's contribution total (FR-08)."
    )
    admits = models.PositiveSmallIntegerField(
        default=1,
        choices=[(1, "1 person"), (2, "2 people (e.g. Couple)")],
        help_text="People one ticket lets in. For 2, the buyer gives both names; one QR code.",
    )
    min_installment_ugx = models.PositiveBigIntegerField(
        "minimum installment (UGX)",
        default=0,
        help_text="Smallest part-payment the Treasurer may record, per ticket, unless the payment "
        "clears the balance. 0 = no minimum.",
    )
    installment_deposit_ugx = models.PositiveBigIntegerField(
        "installment deposit (UGX)",
        null=True,
        blank=True,
        help_text="Allow paying in installments: the first payment needed to hold the seat. "
        "Empty: full payment only.",
    )
    balance_due_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Installments: the full price must be paid by this time.",
    )

    class Meta:
        ordering = ["event", "price_ugx", "name"]

    def __str__(self) -> str:
        return f"{self.name} – {self.event}"

    @property
    def allows_installments(self) -> bool:
        return bool(self.installment_deposit_ugx and self.balance_due_at)

    def on_sale(self, now: datetime | None = None) -> bool:
        now = now or timezone.now()
        return self.sales_start <= now < self.sales_end and self.event.is_public

    def held_or_sold(self, now: datetime | None = None) -> int:
        """Lines in paid orders plus pending orders that haven't expired."""
        return (
            OrderLine.objects.filter(ticket_type=self)
            .filter(Order.holding_stock_q(now or timezone.now(), prefix="order__"))
            .count()
        )

    def remaining(self, now: datetime | None = None) -> int | None:
        if self.quantity_total is None:
            return None
        return max(self.quantity_total - self.held_or_sold(now), 0)


class Order(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for payment"
        PAID = "paid", "Paid"
        FAILED = "failed", "Payment failed"
        REFUNDED = "refunded", "Refunded"
        CANCELLED = "cancelled", "Cancelled"

    reference = models.CharField(max_length=20, unique=True, editable=False)
    access_token = models.CharField(max_length=32, editable=False)
    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="orders")
    buyer_name = models.CharField(max_length=150)
    email = models.EmailField()
    phone = models.CharField(max_length=30)
    total_ugx = models.PositiveBigIntegerField(default=0)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    provider = models.CharField(max_length=30)
    provider_ref = models.CharField(max_length=100, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField()
    status_note = models.CharField(max_length=255, blank=True)
    # Installments (Dinner poster, Dec 2026): the Treasurer records each payment; the seat is
    # held once the deposit is in, and tickets are issued when the full total is paid.
    pay_in_installments = models.BooleanField(default=False)
    deposit_ugx = models.PositiveBigIntegerField(default=0)
    balance_due_at = models.DateTimeField(null=True, blank=True)
    deposit_paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "expires_at"])]

    def __str__(self) -> str:
        return self.reference

    def save(self, *args, **kwargs) -> None:
        if not self.reference:
            self.reference = self._new_reference()
        if not self.access_token:
            self.access_token = secrets.token_urlsafe(16)
        super().save(*args, **kwargs)

    @staticmethod
    def _new_reference() -> str:
        while True:
            ref = f"T-{random_code(6)}"
            if not Order.objects.filter(reference=ref).exists():
                return ref

    @staticmethod
    def holding_stock_q(now: datetime, prefix: str = "") -> Q:
        """Paid orders, pending orders inside their hold, and installment orders whose deposit
        is in (held until the Treasurer cancels them; money received is never forfeited
        automatically)."""
        return (
            Q(**{f"{prefix}status": Order.Status.PAID})
            | Q(**{f"{prefix}status": Order.Status.PENDING, f"{prefix}expires_at__gt": now})
            | Q(
                **{
                    f"{prefix}status": Order.Status.PENDING,
                    f"{prefix}deposit_paid_at__isnull": False,
                }
            )
        )

    @property
    def amount_received_ugx(self) -> int:
        return self.offline_payments.counted().total()

    @property
    def balance_ugx(self) -> int:
        return max(self.total_ugx - self.amount_received_ugx, 0)

    @property
    def deposit_outstanding_ugx(self) -> int:
        return max(self.deposit_ugx - self.amount_received_ugx, 0)

    def balance_overdue(self, now: datetime | None = None) -> bool:
        return bool(
            self.pay_in_installments
            and self.status == Order.Status.PENDING
            and self.balance_due_at
            and (now or timezone.now()) > self.balance_due_at
        )

    def get_absolute_url(self) -> str:
        return reverse("tickets:order", args=[self.reference, self.access_token])

    @property
    def is_expired(self) -> bool:
        return (
            self.status == self.Status.PENDING
            and self.deposit_paid_at is None
            and self.expires_at <= timezone.now()
        )

    # Payable protocol (payments.providers.base.Payable)
    @property
    def amount_ugx(self) -> int:
        return self.total_ugx

    @property
    def payer_name(self) -> str:
        return self.buyer_name

    @property
    def description(self) -> str:
        return f"Tickets for {self.event.title}"


class OrderLine(TimeStampedModel):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="lines")
    ticket_type = models.ForeignKey(TicketType, on_delete=models.PROTECT, related_name="lines")
    holder_name = models.CharField(max_length=150)
    guest_name = models.CharField(
        max_length=150, blank=True, help_text="Second person on a ticket that admits 2."
    )
    reg_number = models.CharField(max_length=30, blank=True)
    unit_price_ugx = models.PositiveBigIntegerField()

    class Meta:
        ordering = ["pk"]


class Ticket(TimeStampedModel):
    line = models.OneToOneField(OrderLine, on_delete=models.PROTECT, related_name="ticket")
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="tickets")
    ticket_type = models.ForeignKey(TicketType, on_delete=models.PROTECT, related_name="tickets")
    holder_name = models.CharField(max_length=150)
    guest_name = models.CharField(max_length=150, blank=True)
    reg_number = models.CharField(max_length=30, blank=True)
    code = models.CharField(max_length=10, unique=True, editable=False)
    checked_in_at = models.DateTimeField(null=True, blank=True)
    checked_in_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    is_void = models.BooleanField(default=False, help_text="Voided when the order is refunded.")

    class Meta:
        ordering = ["pk"]

    def __str__(self) -> str:
        return self.code

    @property
    def people(self) -> str:
        """Holder, plus the second person on a ticket that admits 2."""
        return f"{self.holder_name} & {self.guest_name}" if self.guest_name else self.holder_name

    def save(self, *args, **kwargs) -> None:
        if not self.code:
            self.code = self._new_code()
        super().save(*args, **kwargs)

    @staticmethod
    def _new_code() -> str:
        while True:
            code = random_code(10)
            if not Ticket.objects.filter(code=code).exists():
                return code

    def get_absolute_url(self) -> str:
        return reverse("tickets:ticket", args=[self.code])

    @property
    def event(self) -> Event:
        return self.ticket_type.event


class ContributionRoster(TimeStampedModel):
    """Who is expected to contribute (PLAN.md Q2). Uploaded by the Treasurer as CSV."""

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="roster")
    full_name = models.CharField(max_length=150)
    reg_number = models.CharField(max_length=30)
    email = models.EmailField(blank=True)
    expected_ugx = models.PositiveBigIntegerField(
        "expected (UGX)", null=True, blank=True, help_text="Empty until the class agrees an amount."
    )

    class Meta:
        ordering = ["full_name"]
        constraints = [
            models.UniqueConstraint(fields=["event", "reg_number"], name="unique_roster_reg_number")
        ]

    def __str__(self) -> str:
        return f"{self.full_name} ({self.reg_number})"


def paid_contribution_lines(event: Event):
    return OrderLine.objects.filter(
        order__event=event,
        order__status=Order.Status.PAID,
        ticket_type__counts_toward_contribution=True,
    )


def online_contributions_total(event: Event) -> int:
    return paid_contribution_lines(event).aggregate(t=Sum("unit_price_ugx"))["t"] or 0


class PaymentNotice(TimeStampedModel):
    """A buyer paying in installments says "I've paid" (amount + MoMo/bank transaction ID).
    Nothing counts until the Treasurer confirms it, which records an OfflinePayment."""

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for the Treasurer"
        CONFIRMED = "confirmed", "Confirmed"
        REJECTED = "rejected", "Not found"

    class Method(models.TextChoices):
        MOMO = "momo", "Mobile Money"
        BANK = "bank", "Bank transfer"

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="payment_notices")
    amount_ugx = models.PositiveBigIntegerField("amount (UGX)")
    method = models.CharField(max_length=10, choices=Method.choices)
    transaction_ref = models.CharField("transaction ID", max_length=60)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    handled_at = models.DateTimeField(null=True, blank=True)
    reason = models.CharField(max_length=255, blank=True)
    offline_payment = models.OneToOneField(
        "payments.OfflinePayment",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="notice",
    )

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["order", "transaction_ref"], name="unique_notice_ref_per_order"
            )
        ]

    def __str__(self) -> str:
        return f"{self.order.reference}: {self.amount_ugx} ({self.transaction_ref})"


class ReminderLog(TimeStampedModel):
    """One row per reminder sent, claimed before sending, so a reminder is never sent twice.
    Automatic kinds (deposit, due-Nd, overdue, nudge-K) once per order; `manual` reminders from
    the Treasurer at most once per order per day (EAT)."""

    MANUAL = "manual"

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="reminders")
    kind = models.CharField(max_length=20)
    sent_on = models.DateField(default=timezone.localdate)
    sent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["order", "kind"],
                condition=~models.Q(kind="manual"),
                name="unique_installment_reminder",
            ),
            models.UniqueConstraint(
                fields=["order", "kind", "sent_on"],
                condition=models.Q(kind="manual"),
                name="unique_manual_reminder_per_day",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.order.reference} {self.kind}"


class FinanceDigest(models.Model):
    """The Treasurers' daily summary email: one row per day, claimed before sending."""

    day = models.DateField(unique=True)
    sent_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"Finance digest {self.day}"
