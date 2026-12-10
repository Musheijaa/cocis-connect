"""Payment records, offline payments and donations (spec §8)."""

from __future__ import annotations

import secrets
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse

from core.models import TimeStampedModel
from events.models import Event, EventSeries
from tickets.models import CODE_ALPHABET, ContributionRoster, Order


class Donation(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for payment"
        PAID = "paid", "Received"
        FAILED = "failed", "Payment failed"
        CANCELLED = "cancelled", "Cancelled"

    reference = models.CharField(max_length=20, unique=True, editable=False)
    access_token = models.CharField(max_length=32, editable=False)
    series = models.ForeignKey(EventSeries, on_delete=models.PROTECT, related_name="donations")
    name = models.CharField(max_length=150, blank=True)
    email = models.EmailField()
    phone = models.CharField(max_length=30, blank=True)
    amount_ugx = models.PositiveBigIntegerField("amount (UGX)")
    message = models.CharField(max_length=280, blank=True)
    is_anonymous = models.BooleanField(default=False)
    provider = models.CharField(max_length=30)
    provider_ref = models.CharField(max_length=100, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.reference

    def save(self, *args, **kwargs) -> None:
        if not self.reference:
            while True:
                ref = "D-" + "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
                if not Donation.objects.filter(reference=ref).exists():
                    break
            self.reference = ref
        if not self.access_token:
            self.access_token = secrets.token_urlsafe(16)
        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        return reverse("payments:donation", args=[self.reference, self.access_token])

    @property
    def public_name(self) -> str:
        return "" if self.is_anonymous else (self.name or "")

    # Payable protocol
    @property
    def payer_name(self) -> str:
        return self.name or "Donor"

    @property
    def description(self) -> str:
        return f"Donation to {self.series.name}"


class Payment(TimeStampedModel):
    """One record per provider transaction/notification, kept with its raw payload."""

    provider = models.CharField(max_length=30)
    provider_ref = models.CharField(max_length=100, blank=True)
    # Unique per provider notification: replays are ignored (idempotency).
    provider_event_id = models.CharField(max_length=150, unique=True, null=True, blank=True)
    order = models.ForeignKey(
        Order, null=True, blank=True, on_delete=models.PROTECT, related_name="payments"
    )
    donation = models.ForeignKey(
        Donation, null=True, blank=True, on_delete=models.PROTECT, related_name="payments"
    )
    status = models.CharField(max_length=20)
    amount_ugx = models.PositiveBigIntegerField(default=0)
    currency = models.CharField(max_length=3, default="UGX")
    raw_payload = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.provider} {self.provider_ref} {self.status}"


class OfflinePaymentQuerySet(models.QuerySet):
    def counted(self) -> OfflinePaymentQuerySet:
        """Payments that count towards balances and totals: not waiting for a second approval,
        not reversed, and not themselves reversing entries."""
        return self.filter(status=OfflinePayment.Status.COUNTED)

    def total(self) -> int:
        return self.aggregate(t=models.Sum("amount_ugx"))["t"] or 0


class OfflinePayment(TimeStampedModel):
    """Cash, bank or Mobile Money received by the Treasurer and recorded by hand. Never deleted:
    a correction is a new reversing entry (status REVERSAL, `reverses` the original, which
    becomes REVERSED), with a reason. Large payments wait for a second approver
    (docs/TREASURER_PLAN.md)."""

    class Method(models.TextChoices):
        CASH = "cash", "Cash"
        BANK = "bank", "Bank transfer"
        MOMO = "momo", "Mobile Money"

    class Status(models.TextChoices):
        COUNTED = "counted", "Counted"
        PENDING_APPROVAL = "pending_approval", "Waiting for second approval"
        REVERSED = "reversed", "Reversed"
        REVERSAL = "reversal", "Reversing entry"

    event = models.ForeignKey(
        Event, null=True, blank=True, on_delete=models.PROTECT, related_name="offline_payments"
    )
    order = models.ForeignKey(
        Order, null=True, blank=True, on_delete=models.PROTECT, related_name="offline_payments"
    )
    donation = models.ForeignKey(
        Donation, null=True, blank=True, on_delete=models.PROTECT, related_name="offline_payments"
    )
    roster_entry = models.ForeignKey(
        ContributionRoster,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="offline_payments",
    )
    sponsorship = models.ForeignKey(
        "sponsors.Sponsorship",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="payments",
    )
    amount_ugx = models.PositiveBigIntegerField("amount (UGX)")
    method = models.CharField(max_length=10, choices=Method.choices)
    reference = models.CharField(
        max_length=100, blank=True, help_text="Receipt number, Mobile Money or bank reference."
    )
    received_on = models.DateField(null=True, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    note = models.CharField(max_length=255, blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.COUNTED, db_index=True
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    reverses = models.OneToOneField(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversal"
    )
    reason = models.TextField(blank=True)

    objects = OfflinePaymentQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        order__isnull=False,
                        donation__isnull=True,
                        roster_entry__isnull=True,
                        sponsorship__isnull=True,
                    )
                    | models.Q(
                        order__isnull=True,
                        donation__isnull=False,
                        roster_entry__isnull=True,
                        sponsorship__isnull=True,
                    )
                    | models.Q(
                        order__isnull=True,
                        donation__isnull=True,
                        roster_entry__isnull=False,
                        sponsorship__isnull=True,
                    )
                    | models.Q(
                        order__isnull=True,
                        donation__isnull=True,
                        roster_entry__isnull=True,
                        sponsorship__isnull=False,
                    )
                ),
                name="offline_payment_exactly_one_target",
            ),
            models.CheckConstraint(
                condition=models.Q(amount_ugx__gt=0), name="offline_payment_amount_positive"
            ),
            models.CheckConstraint(
                condition=models.Q(reverses__isnull=True) | ~models.Q(reason=""),
                name="offline_payment_reversal_has_reason",
            ),
        ]
        indexes = [models.Index(fields=["received_on"]), models.Index(fields=["created_at"])]

    @property
    def target(self) -> Any:
        return self.order or self.donation or self.roster_entry or self.sponsorship

    def clean(self) -> None:
        targets = [self.order_id, self.donation_id, self.roster_entry_id, self.sponsorship_id]
        if sum(t is not None for t in targets) != 1:
            raise ValidationError(
                "Record the payment against exactly one order, donation, person or sponsorship."
            )
        if self.amount_ugx is not None and self.amount_ugx <= 0:
            raise ValidationError({"amount_ugx": "Enter an amount above zero."})
