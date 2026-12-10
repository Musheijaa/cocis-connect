"""Student Hub: opportunities and resources shared with CoCIS students of every class
(internships, jobs, hackathons, scholarships, competitions, training and useful resources)."""

from __future__ import annotations

from datetime import date

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils import timezone

from core.models import ImageRenditionsMixin, TimeStampedModel, unique_slug
from core.validators import validate_image_upload, validate_pdf_upload

CLOSING_SOON_DAYS = 7


class PostQuerySet(models.QuerySet["Post"]):
    def published(self) -> PostQuerySet:
        return self.filter(status=Post.Status.PUBLISHED, published_at__lte=timezone.now())

    def open(self, today: date | None = None) -> PostQuerySet:
        """No deadline, or a deadline today or later (EAT)."""
        today = today or timezone.localdate()
        return self.filter(models.Q(deadline__isnull=True) | models.Q(deadline__gte=today))

    def closed(self, today: date | None = None) -> PostQuerySet:
        return self.filter(deadline__lt=today or timezone.localdate())


class Post(ImageRenditionsMixin, TimeStampedModel):
    IMAGE_FIELDS = {"image": "renditions"}

    class Kind(models.TextChoices):
        INTERNSHIP = "internship", "Internship"
        JOB = "job", "Job"
        HACKATHON = "hackathon", "Hackathon"
        SCHOLARSHIP = "scholarship", "Scholarship"
        COMPETITION = "competition", "Competition"
        TRAINING = "training", "Training"
        RESOURCE = "resource", "Resource"

    # icon, plural label for the filter chips
    KIND_META = {
        "internship": ("briefcase", "Internships"),
        "job": ("rocket", "Jobs"),
        "hackathon": ("code", "Hackathons"),
        "scholarship": ("cap", "Scholarships"),
        "competition": ("trophy", "Competitions"),
        "training": ("bulb", "Training"),
        "resource": ("book", "Resources"),
    }

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"

    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.INTERNSHIP)
    title = models.CharField(max_length=150)
    slug = models.SlugField(max_length=80, unique=True, editable=False)
    organisation = models.CharField(
        "offered by", max_length=150, blank=True, help_text="Company, organisation or website."
    )
    summary = models.CharField(
        max_length=240, help_text="One or two sentences shown on the card. Plain text."
    )
    body = models.TextField(
        "details",
        blank=True,
        help_text="What it is, who can apply and how. Blank lines start new paragraphs.",
    )
    link_url = models.URLField(
        "link", blank=True, help_text="Where to apply, register or read more."
    )
    deadline = models.DateField(
        null=True, blank=True, help_text="Last day to apply (EAT). Leave empty if there is none."
    )
    location = models.CharField(
        max_length=100, blank=True, help_text='For example "Kampala", "Remote" or "Online".'
    )
    who_for = models.CharField(
        "who it's for",
        max_length=150,
        blank=True,
        help_text='For example "All years", "Year 3 and 4" or "BSSE and CS".',
    )
    image = models.ImageField(
        "picture", upload_to="hub/%Y/", blank=True, validators=[validate_image_upload]
    )
    image_alt = models.CharField(
        "picture description",
        max_length=200,
        blank=True,
        help_text="Describe the picture for screen readers (required with a picture).",
    )
    renditions = models.JSONField(default=dict, blank=True, editable=False)
    attachment = models.FileField(
        "document (PDF)",
        upload_to="hub/files/%Y/",
        blank=True,
        validators=[validate_pdf_upload],
        help_text="Optional: a guide, call for applications or handbook. PDF, under 10 MB.",
    )
    attachment_name = models.CharField(
        "document title",
        max_length=120,
        blank=True,
        help_text='Shown on the download button, e.g. "Application guide".',
    )
    pinned = models.BooleanField(
        "feature at the top", default=False, help_text="Shown first, in the large card."
    )
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PUBLISHED, db_index=True
    )
    published_at = models.DateTimeField(null=True, blank=True)
    posted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="hub_posts"
    )

    objects = PostQuerySet.as_manager()

    class Meta:
        ordering = ["-pinned", "-published_at", "-created_at"]
        indexes = [models.Index(fields=["status", "deadline"])]

    def __str__(self) -> str:
        return self.title

    def clean(self) -> None:
        if self.image and not self.image_alt.strip():
            raise ValidationError({"image_alt": "Describe the picture for screen readers."})

    @property
    def attachment_label(self) -> str:
        return self.attachment_name.strip() or "Download the document"

    @property
    def attachment_size(self) -> str:
        try:
            size = self.attachment.size
        except (OSError, ValueError):
            return ""
        return (
            f"{size / 1024 / 1024:.1f} MB" if size >= 1024 * 1024 else f"{max(size // 1024, 1)} KB"
        )

    def save(self, *args, **kwargs) -> None:
        if not self.slug:
            self.slug = unique_slug(self, self.title)
        if self.status == self.Status.PUBLISHED and self.published_at is None:
            self.published_at = timezone.now()
        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        return reverse("hub:detail", args=[self.slug])

    # --- State helpers (no business logic in templates) --------------------------------------

    @property
    def icon(self) -> str:
        return self.KIND_META[self.kind][0]

    def days_left(self, today: date | None = None) -> int | None:
        if self.deadline is None:
            return None
        return (self.deadline - (today or timezone.localdate())).days

    @property
    def is_closed(self) -> bool:
        left = self.days_left()
        return left is not None and left < 0

    @property
    def closing_soon(self) -> bool:
        left = self.days_left()
        return left is not None and 0 <= left <= CLOSING_SOON_DAYS

    @property
    def deadline_label(self) -> str:
        left = self.days_left()
        if left is None:
            return "Open"
        if left < 0:
            return "Closed"
        if left == 0:
            return "Closes today"
        if left == 1:
            return "Closes tomorrow"
        if left <= CLOSING_SOON_DAYS:
            return f"{left} days left"
        return f"Closes {self.deadline:%-d %b}"
