"""Where an event's tickets are sold (user decisions 2026-12-10 and 2026-12-12).

Tickets, payments and the money follow-up are all on the partner's own platform, Custospark
Events. We keep only TicketingLink: the address every "Reserve your seat" / "Buy ticket" button
opens (or, for a partner that offers one, an embedded module).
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
    embed_kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.IFRAME)
    embed_url = models.URLField(
        "embed address",
        blank=True,
        help_text="Only for a partner with an embeddable module. It must be on an allowed "
        "partner address (TICKETING_EMBED_ORIGINS).",
    )
    link_url = models.URLField(
        "ticket page",
        blank=True,
        help_text="The event's page on the ticketing partner's site (e.g. events.custospark.com). "
        "Every Reserve your seat button opens it.",
    )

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
