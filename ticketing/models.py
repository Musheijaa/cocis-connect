"""Ticketing by an outside partner (user decision 2026-12-10).

The partner sells the tickets with its own module, embedded on our event pages. We keep:
- TicketingLink: how an event connects to the partner (the embed and their event id);
- PartnerSale: each sale the partner reports to our signed webhook, so the Treasurer can follow
  the money and the class contribution here. Their data is the record; we never change it.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from core.models import TimeStampedModel


def allowed_origins() -> list[str]:
    return [o.rstrip("/") for o in settings.TICKETING_EMBED_ORIGINS]


def origin_of(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


class TicketingLink(TimeStampedModel):
    class Kind(models.TextChoices):
        IFRAME = "iframe", "Page in a frame (iframe)"
        SCRIPT = "script", "Script that draws the module"

    event = models.OneToOneField("events.Event", on_delete=models.CASCADE, related_name="ticketing")
    partner_event_ref = models.CharField(
        "partner's event ID",
        max_length=100,
        unique=True,
        help_text="The ID the partner uses for this event. Their sales are matched by it.",
    )
    embed_kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.IFRAME)
    embed_url = models.URLField(
        "embed address",
        blank=True,
        help_text="The address the partner gives you for their ticket module. It must be on an "
        "allowed partner address (TICKETING_EMBED_ORIGINS).",
    )
    link_url = models.URLField(
        "ticket page link",
        blank=True,
        help_text="Optional: their full ticket page, offered as 'Open in a new tab'.",
    )
    counting_ticket_types = models.CharField(
        "ticket types that count toward the class contribution",
        max_length=300,
        blank=True,
        help_text="Names as the partner sends them, separated by commas. Empty: every ticket "
        "counts.",
    )
    last_sync_at = models.DateTimeField(null=True, blank=True, editable=False)

    def __str__(self) -> str:
        return f"Ticketing for {self.event}"

    def clean(self) -> None:
        allowed = allowed_origins()
        for field in ("embed_url", "link_url"):
            url = getattr(self, field)
            if url and not url.startswith("https://"):
                raise ValidationError({field: "Use an https:// address."})
            if field == "embed_url" and url and origin_of(url) not in allowed:
                raise ValidationError(
                    {field: "This address is not an allowed partner address. Ask the site's "
                     "Super-admin to add it to TICKETING_EMBED_ORIGINS."}
                )  # fmt: skip

    @property
    def embed_ready(self) -> bool:
        return bool(self.embed_url) and origin_of(self.embed_url) in allowed_origins()

    def counts(self, ticket_type: str) -> bool:
        names = [n.strip().lower() for n in self.counting_ticket_types.split(",") if n.strip()]
        return not names or ticket_type.strip().lower() in names


class PartnerSale(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Not paid yet"
        PARTIAL = "partial", "Part-paid"
        PAID = "paid", "Paid in full"
        REFUNDED = "refunded", "Refunded"
        CANCELLED = "cancelled", "Cancelled"

    link = models.ForeignKey(TicketingLink, on_delete=models.CASCADE, related_name="sales")
    external_id = models.CharField("partner's sale ID", max_length=100, unique=True)
    status = models.CharField(max_length=10, choices=Status.choices)
    ticket_type = models.CharField(max_length=100, blank=True)
    quantity = models.PositiveIntegerField(default=1)
    total_ugx = models.PositiveBigIntegerField(default=0)
    paid_ugx = models.PositiveBigIntegerField(default=0)
    # Personal data (DPPA 2019): only what the Treasurer needs to follow up a balance.
    buyer_name = models.CharField(max_length=150, blank=True)
    buyer_email = models.EmailField(blank=True)
    buyer_phone = models.CharField(max_length=40, blank=True)
    reg_number = models.CharField(max_length=40, blank=True)
    partner_updated_at = models.DateTimeField()
    raw = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-partner_updated_at"]
        indexes = [models.Index(fields=["link", "status"])]

    def __str__(self) -> str:
        return f"{self.external_id} ({self.get_status_display()})"

    @property
    def owed_ugx(self) -> int:
        if self.status in (self.Status.REFUNDED, self.Status.CANCELLED):
            return 0
        return max(self.total_ugx - self.paid_ugx, 0)


class WebhookReceipt(models.Model):
    """One row per accepted delivery id: a replayed delivery is answered but not applied."""

    delivery_id = models.CharField(max_length=100, unique=True)
    received_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return self.delivery_id
