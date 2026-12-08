"""Sponsors, tiers, sponsorships, exhibitors and enquiries (FR-10..FR-12, CW-09).

Tier names, minimums, slots and where logos appear are data (SponsorTier), not code.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q, Sum
from django.urls import reverse

from core.models import ImageRenditionsMixin, TimeStampedModel, unique_slug
from core.validators import validate_image_upload
from events.models import Event, EventSeries


class SponsorTier(TimeStampedModel):
    class Placement(models.TextChoices):
        PRESENTED_BY = (
            "presented_by",
            "“Presented by” on every page of the series, and the home page",
        )
        SERIES_WIDE = "series_wide", "Logo on every page of the series"
        ALLOCATED = "allocated", "Logo on the events it supports"
        DIRECTORY = "directory", "Exhibitor directory listing only"

    name = models.CharField(max_length=60)
    rank = models.PositiveSmallIntegerField(
        unique=True, help_text="1 is the top tier. Logo size and order follow the rank."
    )
    min_amount_ugx = models.PositiveBigIntegerField("minimum (UGX)", default=0)
    max_slots = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="Leave empty for unlimited."
    )
    benefits = models.TextField(help_text="One benefit per line.")
    allows_in_kind = models.BooleanField(default=False)
    placement = models.CharField(max_length=20, choices=Placement.choices)
    has_profile = models.BooleanField(
        default=False, help_text="Sponsors in this tier get a profile page with a jobs link."
    )

    class Meta:
        ordering = ["rank"]

    def __str__(self) -> str:
        return self.name

    @property
    def benefit_list(self) -> list[str]:
        return [b.strip() for b in self.benefits.splitlines() if b.strip()]

    @property
    def logo_size(self) -> str:
        """CSS size class by rank (FR-11)."""
        return {1: "xl", 2: "lg", 3: "md"}.get(self.rank, "sm")

    def taken_slots(self, series: EventSeries) -> int:
        return self.sponsorships.filter(series=series).active().count()

    def slots_left(self, series: EventSeries) -> int | None:
        if self.max_slots is None:
            return None
        return max(self.max_slots - self.taken_slots(series), 0)


class Sponsor(ImageRenditionsMixin, TimeStampedModel):
    IMAGE_FIELDS = {"logo": "logo_renditions"}

    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=80, unique=True, blank=True)
    logo = models.ImageField(upload_to="sponsors/", blank=True, validators=[validate_image_upload])
    logo_renditions = models.JSONField(default=dict, blank=True, editable=False)
    website = models.URLField(blank=True)
    about = models.TextField(blank=True)
    jobs_url = models.URLField("jobs page", blank=True)
    contact_name = models.CharField(max_length=150, blank=True)
    contact_email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    is_sample = models.BooleanField(
        default=False, help_text="Fictional sample data. Delete before launch."
    )

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self.slug:
            self.slug = unique_slug(self, self.name)
        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        return reverse("sponsors:profile", args=[self.slug])


class SponsorshipQuerySet(models.QuerySet["Sponsorship"]):
    def active(self) -> SponsorshipQuerySet:
        """Pledged or paid: shown publicly and holding a tier slot."""
        return self.filter(status__in=[Sponsorship.Status.PLEDGED, Sponsorship.Status.PAID])

    def totals(self) -> tuple[int, int]:
        """(paid, pledged) in UGX. In-kind counts at its declared value (PLAN.md Q1)."""
        paid = self.filter(status=Sponsorship.Status.PAID).aggregate(t=Sum("amount_ugx"))["t"]
        pledged = self.filter(status=Sponsorship.Status.PLEDGED).aggregate(t=Sum("amount_ugx"))["t"]
        return paid or 0, pledged or 0


class Sponsorship(TimeStampedModel):
    """A sponsor's support for a series. Recorded offline by the Treasurer (invoice, not checkout)."""

    class Status(models.TextChoices):
        ENQUIRY = "enquiry", "Enquiry"
        PLEDGED = "pledged", "Pledged"
        PAID = "paid", "Paid"
        CANCELLED = "cancelled", "Cancelled"

    sponsor = models.ForeignKey(Sponsor, on_delete=models.PROTECT, related_name="sponsorships")
    series = models.ForeignKey(EventSeries, on_delete=models.PROTECT, related_name="sponsorships")
    tier = models.ForeignKey(SponsorTier, on_delete=models.PROTECT, related_name="sponsorships")
    amount_ugx = models.PositiveBigIntegerField(
        "amount (UGX)", help_text="Cash amount, or the agreed value of an in-kind sponsorship."
    )
    in_kind_description = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PLEDGED)
    events = models.ManyToManyField(
        Event,
        blank=True,
        related_name="sponsorships",
        help_text="Events this sponsor supports: their logo shows on these event pages.",
    )
    allocated_to = models.ForeignKey(
        Event,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="allocated_sponsorships",
        help_text="Which event's budget the money goes to.",
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    objects = SponsorshipQuerySet.as_manager()

    class Meta:
        ordering = ["tier__rank", "sponsor__name"]

    def __str__(self) -> str:
        return f"{self.sponsor} – {self.tier} ({self.series})"

    def clean(self) -> None:
        errors: dict[str, str] = {}
        if self.tier_id is None or self.series_id is None:
            return
        in_kind = bool(self.in_kind_description.strip())
        if in_kind and not self.tier.allows_in_kind:
            errors["in_kind_description"] = (
                f"The {self.tier.name} tier doesn't accept in-kind support."
            )
        if (
            not in_kind
            and self.amount_ugx is not None
            and self.amount_ugx < self.tier.min_amount_ugx
        ):
            errors["amount_ugx"] = (
                f"The {self.tier.name} tier starts at UGX {self.tier.min_amount_ugx:,}."
            )
        if (
            self.status in (self.Status.PLEDGED, self.Status.PAID)
            and self.tier.max_slots is not None
        ):
            taken = (
                Sponsorship.objects.filter(series_id=self.series_id, tier_id=self.tier_id)
                .active()
                .exclude(pk=self.pk)
                .count()
            )
            if taken >= self.tier.max_slots:
                errors["tier"] = f"All {self.tier.max_slots} {self.tier.name} slots are taken."
        if self.allocated_to_id and self.allocated_to.series_id != self.series_id:
            errors["allocated_to"] = "Choose an event in this series."
        if errors:
            raise ValidationError(errors)


class SponsorEnquiry(TimeStampedModel):
    class Kind(models.TextChoices):
        SPONSOR = "sponsor", "Sponsor"
        EXHIBIT = "exhibit", "Exhibit at the Career Fair"

    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.SPONSOR)
    series = models.ForeignKey(
        EventSeries, null=True, blank=True, on_delete=models.SET_NULL, related_name="enquiries"
    )
    company = models.CharField(max_length=150)
    contact_name = models.CharField(max_length=150)
    email = models.EmailField()
    phone = models.CharField(max_length=30, blank=True)
    tier_interest = models.ForeignKey(
        SponsorTier,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="tier of interest",
    )
    message = models.TextField(blank=True)
    handled = models.BooleanField(default=False)

    class Meta:
        ordering = ["handled", "-created_at"]
        verbose_name_plural = "sponsor enquiries"

    def __str__(self) -> str:
        return f"{self.company} ({self.get_kind_display()})"


class ExhibitorQuerySet(models.QuerySet["Exhibitor"]):
    def search(self, query: str) -> ExhibitorQuerySet:
        query = (query or "").strip()
        if not query:
            return self
        return self.filter(
            Q(company_name__icontains=query)
            | Q(roles_offered__icontains=query)
            | Q(booth__iexact=query)
        )


class Exhibitor(TimeStampedModel):
    """A company exhibiting at the Career Fair (FR-12)."""

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="exhibitors")
    sponsor = models.ForeignKey(
        Sponsor, null=True, blank=True, on_delete=models.SET_NULL, related_name="exhibitions"
    )
    company_name = models.CharField(max_length=150)
    booth = models.CharField(max_length=30, blank=True)
    roles_offered = models.TextField(
        blank=True, help_text="Internships and jobs on offer, one per line."
    )
    website = models.URLField(blank=True)

    objects = ExhibitorQuerySet.as_manager()

    class Meta:
        ordering = ["company_name"]

    def __str__(self) -> str:
        return self.company_name

    @property
    def role_list(self) -> list[str]:
        return [r.strip() for r in self.roles_offered.splitlines() if r.strip()]
