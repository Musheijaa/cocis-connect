"""Sponsors and exhibitors. Tiers, sponsorships and enquiries arrive in milestone 4."""

from __future__ import annotations

from typing import Any

from django.db import models
from django.db.models import Q

from core.models import ImageRenditionsMixin, TimeStampedModel, unique_slug
from core.validators import validate_image_upload
from events.models import Event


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
