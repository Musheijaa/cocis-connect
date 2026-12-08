"""Payment records, offline payments and donations (spec §8)."""

from __future__ import annotations

import secrets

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


class OfflinePayment(TimeStampedModel):
    """Cash, bank or Mobile Money received by the Treasurer and recorded by hand."""

    class Method(models.TextChoices):
        CASH = "cash", "Cash"
        BANK = "bank", "Bank transfer"
        MOMO = "momo", "Mobile Money"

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
    amount_ugx = models.PositiveBigIntegerField("amount (UGX)")
    method = models.CharField(max_length=10, choices=Method.choices)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def clean(self) -> None:
        targets = [self.order_id, self.donation_id, self.roster_entry_id]
        if sum(t is not None for t in targets) != 1:
            raise ValidationError(
                "Record the payment against exactly one order, donation or person."
            )
        if self.amount_ugx is not None and self.amount_ugx <= 0:
            raise ValidationError({"amount_ugx": "Enter an amount above zero."})
