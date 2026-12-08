"""Career Week: Fair projects, pitch slots, Dinner award categories and nominees."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse

from core.models import ImageRenditionsMixin, TimeStampedModel, unique_slug
from core.validators import validate_image_upload
from events.models import Event


class ProjectQuerySet(models.QuerySet["Project"]):
    def accepted(self) -> ProjectQuerySet:
        return self.filter(status=Project.Status.ACCEPTED)


class Project(ImageRenditionsMixin, TimeStampedModel):
    class Status(models.TextChoices):
        SUBMITTED = "submitted", "Submitted"
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Not accepted"

    IMAGE_FIELDS = {"image": "image_renditions"}

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="projects")
    title = models.CharField(max_length=150)
    slug = models.SlugField(max_length=80, unique=True, editable=False)
    team_name = models.CharField(max_length=100)
    members = models.TextField(help_text="Team members, one per line.")
    programme = models.CharField(max_length=100)
    summary = models.TextField(max_length=1000)
    image = models.ImageField(upload_to="projects/", blank=True, validators=[validate_image_upload])
    image_alt = models.CharField("image alt text", max_length=200, blank=True)
    image_renditions = models.JSONField(default=dict, blank=True, editable=False)
    demo_url = models.URLField("demo link", blank=True)
    repo_url = models.URLField("code repository link", blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SUBMITTED)
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="submitted_projects",
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="reviewed_projects",
    )
    review_note = models.TextField(blank=True)

    objects = ProjectQuerySet.as_manager()

    class Meta:
        ordering = ["title"]

    def __str__(self) -> str:
        return self.title

    def clean(self) -> None:
        if self.image and not self.image_alt.strip():
            raise ValidationError({"image_alt": "Describe the image for screen readers."})

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self.slug:
            self.slug = unique_slug(self, self.title)
        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        return reverse("programme:project", args=[self.slug])

    @property
    def member_list(self) -> list[str]:
        return [m.strip() for m in self.members.splitlines() if m.strip()]


class PitchSlot(TimeStampedModel):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="pitch_slots")
    starts_at = models.DateTimeField()
    room = models.CharField(max_length=100)
    project = models.OneToOneField(
        Project, null=True, blank=True, on_delete=models.SET_NULL, related_name="pitch_slot"
    )

    class Meta:
        ordering = ["starts_at", "room"]

    def __str__(self) -> str:
        return f"{self.starts_at:%H:%M} {self.room}"


class AwardCategory(TimeStampedModel):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="award_categories")
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    order = models.PositiveSmallIntegerField(default=0)
    nominees_published = models.BooleanField(
        default=False, help_text="Show this category's nominees on the Dinner page."
    )

    class Meta:
        ordering = ["order", "name"]
        verbose_name_plural = "award categories"

    def __str__(self) -> str:
        return self.name

    @property
    def winners(self) -> list[Nominee]:
        return [n for n in self.nominees.all() if n.is_winner]


class Nominee(TimeStampedModel):
    category = models.ForeignKey(AwardCategory, on_delete=models.CASCADE, related_name="nominees")
    name = models.CharField(max_length=150)
    project = models.ForeignKey(
        Project,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="nominations",
        help_text="Link to a Career Fair project, if the nominee pitched there.",
    )
    citation = models.TextField(blank=True)
    is_winner = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    def clean(self) -> None:
        if self.project_id and self.project.status != Project.Status.ACCEPTED:
            raise ValidationError({"project": "Only accepted Career Fair projects can be linked."})
