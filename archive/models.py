"""Galleries for past events and for a series as a whole (e.g. a football tournament, FT-09)."""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from core.models import ImageRenditionsMixin, TimeStampedModel
from core.validators import validate_image_upload
from events.models import Event, EventSeries


class GalleryImage(ImageRenditionsMixin, TimeStampedModel):
    IMAGE_FIELDS = {"image": "renditions"}

    event = models.ForeignKey(
        Event, null=True, blank=True, on_delete=models.CASCADE, related_name="gallery_images"
    )
    series = models.ForeignKey(
        EventSeries, null=True, blank=True, on_delete=models.CASCADE, related_name="gallery_images"
    )
    image = models.ImageField(upload_to="gallery/%Y/", validators=[validate_image_upload])
    alt_text = models.CharField(
        max_length=200, help_text="Describe the photo for people using screen readers (required)."
    )
    caption = models.CharField(max_length=200, blank=True)
    credit = models.CharField(
        max_length=200,
        blank=True,
        help_text="Photographer and licence if the photo isn't yours, e.g. 'Photo: A. Name, CC BY-SA 4.0'.",
    )
    credit_url = models.URLField("credit link", blank=True)
    order = models.PositiveSmallIntegerField(default=0)
    renditions = models.JSONField(default=dict, blank=True, editable=False)

    class Meta:
        ordering = ["order", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(event__isnull=False, series__isnull=True)
                | Q(event__isnull=True, series__isnull=False),
                name="gallery_image_event_xor_series",
            )
        ]

    def __str__(self) -> str:
        return self.caption or self.alt_text

    def clean(self) -> None:
        if (self.event_id is None) == (self.series_id is None):
            raise ValidationError("A photo belongs to one event or one series.")
        if not self.alt_text.strip():
            raise ValidationError({"alt_text": "Describe the photo for screen readers."})
