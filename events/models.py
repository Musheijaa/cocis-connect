from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.urls import reverse
from django.utils import timezone
from django.utils.functional import cached_property

from core.models import ImageRenditionsMixin, TimeStampedModel, unique_slug
from core.validators import validate_image_upload

# Top-level paths used by the site; a series slug can't take one (series live at /<slug>/).
RESERVED_SERIES_SLUGS = {
    "hub",
    "admin",
    "accounts",
    "events",
    "manage",
    "partners",
    "projects",
    "privacy",
    "contact",
    "healthz",
    "static",
    "media",
    "tickets",
    "orders",
    "payments",
    "donate",
    "donations",
    "archive",
    "search",
    "football",
    "decides",
    "sponsors",
    "api",
}


@dataclass(frozen=True)
class Face:
    image: Any
    renditions: dict
    alt: str
    is_flyer: bool = False

    @property
    def position(self) -> str:
        """Flyers are cropped from the top, where their title is."""
        return "object-top" if self.is_flyer else "object-center"


class EventSeries(ImageRenditionsMixin, TimeStampedModel):
    """A group of events that share a page, e.g. Career Week 2027 or Football 2027."""

    class Kind(models.TextChoices):
        CAREER_WEEK = "career_week", "Career Week"
        FOOTBALL = "football", "Football tournament"
        ELECTIONS = "elections", "Elections"
        OTHER = "other", "Other"

    IMAGE_FIELDS = {"hero_image": "hero_renditions"}
    HERO_IMAGE_FIELDS = frozenset({"hero_image"})

    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=80, unique=True)
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.OTHER)
    year = models.PositiveSmallIntegerField()
    headline = models.CharField(
        max_length=120,
        blank=True,
        help_text="Big line on the home page when this series is featured. Empty: the name.",
    )
    description = models.TextField(blank=True)
    about = models.TextField(
        blank=True,
        help_text="The longer story on the series page: what it is, who it's for, how to take "
        "part. Blank lines start new paragraphs.",
    )
    hero_image = models.ImageField(
        upload_to="series/", blank=True, validators=[validate_image_upload]
    )
    hero_image_alt = models.CharField("hero image alt text", max_length=200, blank=True)
    hero_image_credit = models.CharField(
        "hero image credit",
        max_length=200,
        blank=True,
        help_text="Photographer and licence if the photo isn't yours, e.g. 'Photo: A. Name, CC BY-SA 4.0'.",
    )
    hero_image_credit_url = models.URLField("hero image credit link", blank=True)
    hero_renditions = models.JSONField(default=dict, blank=True, editable=False)
    theme_color = models.CharField(
        max_length=7,
        default="#1e40af",
        validators=[RegexValidator(r"^#[0-9a-fA-F]{6}$", "Use a hex colour like #1e40af.")],
    )
    # Career Week: which events are the Fair and the Dinner.
    fair_event = models.ForeignKey(
        "Event",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="Career Week only: the Career Fair event.",
    )
    dinner_event = models.ForeignKey(
        "Event",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="Career Week only: the CoCIS Dinner event.",
    )

    class Meta:
        ordering = ["-year", "name"]
        verbose_name_plural = "event series"

    def __str__(self) -> str:
        return self.name

    def clean(self) -> None:
        errors: dict[str, str] = {}
        if self.hero_image and not self.hero_image_alt.strip():
            errors["hero_image_alt"] = "Describe the image for screen readers."
        if self.slug in RESERVED_SERIES_SLUGS:
            errors["slug"] = "This address is used by another part of the site. Choose another."
        for field in ("fair_event", "dinner_event"):
            event = getattr(self, field)
            if event is not None and self.pk and event.series_id != self.pk:
                errors[field] = "Choose an event that belongs to this series."
        if errors:
            raise ValidationError(errors)

    def get_absolute_url(self) -> str:
        if self.kind == self.Kind.FOOTBALL and hasattr(self, "tournament"):
            return self.tournament.get_absolute_url()
        return reverse("programme:series", args=[self.slug])

    def public_events(self) -> EventQuerySet:
        return self.events.filter(status=Event.Status.PUBLISHED)

    def is_over(self, now: datetime | None = None) -> bool:
        """True once every published event in the series has ended (CW-10 recap mode)."""
        events = self.public_events()
        return events.exists() and not events.not_ended(now).exists()


class EventQuerySet(models.QuerySet["Event"]):
    def published(self) -> EventQuerySet:
        return self.filter(status=Event.Status.PUBLISHED)

    def not_ended(self, now: datetime | None = None) -> EventQuerySet:
        return self.filter(ends_at__gt=now or timezone.now())

    def ended(self, now: datetime | None = None) -> EventQuerySet:
        return self.filter(ends_at__lte=now or timezone.now())

    def managed_by(self, user: Any) -> EventQuerySet:
        """Events the user organises; every event for a Super-admin (they edit all content)."""
        if getattr(user, "is_superuser", False) and user.is_active:
            return self.all()
        return self.filter(Q(owner=user) | Q(co_organisers=user)).distinct()


class Event(ImageRenditionsMixin, TimeStampedModel):
    class Type(models.TextChoices):
        CAREER = "career", "Career"
        SOCIAL = "social", "Social"
        TECH = "tech", "Tech"
        GUILD = "guild", "Guild"
        AWARDS = "awards", "Awards"
        SPORTS = "sports", "Sports"
        ELECTIONS = "elections", "Elections"
        OTHER = "other", "Other"

    class Audience(models.TextChoices):
        ALL = "all", "Everyone"
        FINALISTS = "finalists", "Finalists"
        PROGRAMME = "programme", "One programme"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PENDING = "pending", "Waiting for approval"
        PUBLISHED = "published", "Published"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"

    IMAGE_FIELDS = {"cover_image": "cover_renditions"}

    series = models.ForeignKey(
        EventSeries, null=True, blank=True, on_delete=models.SET_NULL, related_name="events"
    )
    title = models.CharField(max_length=150)
    slug = models.SlugField(max_length=80, unique=True, editable=False)
    type = models.CharField(max_length=20, choices=Type.choices, default=Type.OTHER)
    audience = models.CharField(max_length=20, choices=Audience.choices, default=Audience.ALL)
    audience_detail = models.CharField(
        max_length=100, blank=True, help_text="Which programme, when the audience is one programme."
    )
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    venue = models.CharField(max_length=200)
    map_url = models.URLField("map link", blank=True)
    summary = models.CharField(
        max_length=300, help_text="One or two sentences for cards and shares."
    )
    body = models.TextField(blank=True)
    cover_image = models.ImageField(
        upload_to="events/", blank=True, validators=[validate_image_upload]
    )
    cover_image_alt = models.CharField("cover image alt text", max_length=200, blank=True)
    cover_image_credit = models.CharField(
        "cover image credit",
        max_length=200,
        blank=True,
        help_text="Photographer and licence if the photo isn't yours, e.g. 'Photo: A. Name, CC BY-SA 4.0'.",
    )
    cover_image_credit_url = models.URLField("cover image credit link", blank=True)
    cover_renditions = models.JSONField(default=dict, blank=True, editable=False)

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="owned_events"
    )
    co_organisers = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True, related_name="co_organised_events"
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="approved_events",
    )
    published_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)
    cancellation_reason = models.TextField(blank=True)

    is_paid = models.BooleanField(default=False, help_text="Entry needs a ticket.")
    contribution_target_ugx = models.PositiveBigIntegerField(
        "contribution target (UGX)", null=True, blank=True
    )
    order_in_series = models.PositiveSmallIntegerField(default=0)
    budget_ugx = models.PositiveBigIntegerField("budget (UGX)", null=True, blank=True)
    sponsorship_target_ugx = models.PositiveBigIntegerField(
        "sponsorship target (UGX)", null=True, blank=True
    )

    objects = EventQuerySet.as_manager()

    class Meta:
        ordering = ["starts_at"]
        indexes = [models.Index(fields=["status", "starts_at"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(ends_at__gt=models.F("starts_at")), name="event_ends_after_start"
            )
        ]

    def __str__(self) -> str:
        return self.title

    def clean(self) -> None:
        errors: dict[str, str] = {}
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            errors["ends_at"] = "The event must end after it starts."
        if self.cover_image and not self.cover_image_alt.strip():
            errors["cover_image_alt"] = "Describe the image for screen readers."
        if self.audience == self.Audience.PROGRAMME and not self.audience_detail.strip():
            errors["audience_detail"] = "Say which programme this event is for."
        if errors:
            raise ValidationError(errors)

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self.slug:
            self.slug = unique_slug(self, self.title)
        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        return reverse("events:detail", args=[self.slug])

    # --- State helpers (no business logic in templates) --------------------------------------

    def has_started(self, now: datetime | None = None) -> bool:
        return (now or timezone.now()) >= self.starts_at

    def has_ended(self, now: datetime | None = None) -> bool:
        return (now or timezone.now()) >= self.ends_at

    @property
    def is_past(self) -> bool:
        return self.has_ended()

    @cached_property
    def face(self) -> Face | None:
        """The image that represents the event on cards and its page: the official flyer when
        there is one (it is the event's look), otherwise the cover photo."""
        flyer = next(iter(self.flyers.all()), None)  # uses prefetch_related("flyers") if set
        if flyer is not None:
            return Face(flyer.image, flyer.renditions, flyer.alt_text, is_flyer=True)
        if self.cover_image:
            return Face(self.cover_image, self.cover_renditions, self.cover_image_alt)
        return None

    @property
    def is_public(self) -> bool:
        """Visible to visitors: published, or cancelled after having been published."""
        return self.status == self.Status.PUBLISHED or (
            self.status == self.Status.CANCELLED and self.published_at is not None
        )

    @property
    def organisers(self) -> list[Any]:
        return [self.owner, *self.co_organisers.exclude(pk=self.owner_id)]

    @property
    def audience_label(self) -> str:
        if self.audience == self.Audience.PROGRAMME and self.audience_detail:
            return self.audience_detail
        return self.get_audience_display()


class ProgrammeItem(TimeStampedModel):
    """One row of an event's agenda."""

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="programme_items")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField(null=True, blank=True)
    title = models.CharField(max_length=150)
    location = models.CharField(max_length=120, blank=True)
    speaker = models.CharField(max_length=150, blank=True)

    class Meta:
        ordering = ["starts_at", "pk"]

    def __str__(self) -> str:
        return f"{self.starts_at:%H:%M} {self.title}"

    def clean(self) -> None:
        if self.ends_at and self.starts_at and self.ends_at <= self.starts_at:
            raise ValidationError({"ends_at": "Must be after the start time."})


class Flyer(ImageRenditionsMixin, TimeStampedModel):
    """An event's official flyer or poster (e.g. the Dinner's ticket and installment flyers),
    shown in full on the event page; not cropped like a cover image."""

    IMAGE_FIELDS = {"image": "renditions"}

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="flyers")
    image = models.ImageField(upload_to="flyers/%Y/", validators=[validate_image_upload])
    alt_text = models.CharField(
        max_length=300,
        help_text="Say what the flyer says (dates, prices, venue) for screen-reader users.",
    )
    label = models.CharField(
        max_length=40,
        blank=True,
        help_text="Short name, e.g. 'Tickets' or 'Instalments'. The event page shows the first "
        "flyer; on the Dinner page a flyer labelled 'Instalments' sits beside the tickets.",
    )
    order = models.PositiveSmallIntegerField(default=0)
    renditions = models.JSONField(default=dict, blank=True, editable=False)

    class Meta:
        ordering = ["order", "pk"]

    def __str__(self) -> str:
        return f"Flyer for {self.event}"

    def clean(self) -> None:
        if not self.alt_text.strip():
            raise ValidationError({"alt_text": "Describe the flyer for screen readers."})


class AnnouncementQuerySet(models.QuerySet["Announcement"]):
    def live(self, now: datetime | None = None) -> AnnouncementQuerySet:
        return self.filter(published_at__lte=now or timezone.now())


class Announcement(ImageRenditionsMixin, TimeStampedModel):
    IMAGE_FIELDS = {"image": "renditions"}

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="announcements")
    title = models.CharField(max_length=150)
    body = models.TextField()
    pinned = models.BooleanField(default=False)
    published_at = models.DateTimeField(default=timezone.now)
    # Optional photo for the news list (Dec 2026); without one the event's picture is used.
    image = models.ImageField(
        "photo", upload_to="news/%Y/", blank=True, validators=[validate_image_upload]
    )
    image_alt = models.CharField(
        "photo description",
        max_length=200,
        blank=True,
        help_text="Describe the photo for screen readers (required with a photo).",
    )
    renditions = models.JSONField(default=dict, blank=True, editable=False)

    objects = AnnouncementQuerySet.as_manager()

    class Meta:
        ordering = ["-pinned", "-published_at"]

    def __str__(self) -> str:
        return self.title

    def clean(self) -> None:
        if self.image and not self.image_alt.strip():
            raise ValidationError(
                {"image_alt": "Describe the photo (alt text) for screen readers."}
            )

    @property
    def face(self) -> Face | None:
        """The news item's own photo, else its event's picture (flyer or cover)."""
        if self.image:
            return Face(self.image, self.renditions, self.image_alt)
        return self.event.face


class RSVP(TimeStampedModel):
    """FR-06: a place at a free event. One per email per event."""

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="rsvps")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rsvps",
    )
    name = models.CharField(max_length=150)
    email = models.EmailField()
    reg_number = models.CharField("registration number", max_length=30, blank=True)
    attended = models.BooleanField(default=False)

    class Meta:
        ordering = ["created_at"]
        verbose_name = "RSVP"
        constraints = [
            models.UniqueConstraint("event", Lower("email"), name="rsvp_one_per_email_per_event")
        ]

    def __str__(self) -> str:
        return f"{self.name} – {self.event}"


class ReminderSent(models.Model):
    """FR-07: one row per (event, email, window), so reminders are never sent twice."""

    class Kind(models.TextChoices):
        H48 = "48h", "48 hours before"
        H3 = "3h", "3 hours before"

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="reminders_sent")
    recipient_email = models.EmailField()
    kind = models.CharField(max_length=3, choices=Kind.choices)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["event", "recipient_email", "kind"], name="reminder_once_per_window"
            )
        ]

    def __str__(self) -> str:
        return f"{self.kind} {self.recipient_email} {self.event}"
