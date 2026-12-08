"""CoCIS Decides: tells people that elections are happening (PLAN.md decision, 2026-12-08).

An election is an ordinary Event of type "elections", drafted by an organiser and published
by an Approver. These models add what the event page needs: how and where to vote, the
positions with candidate names, and a link to the official results posted elsewhere.
The site does not run the election: no voting, candidate profiles or result counting.
"""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import models

from core.models import TimeStampedModel
from events.models import Event


class ElectionInfo(TimeStampedModel):
    event = models.OneToOneField(Event, on_delete=models.CASCADE, related_name="election_info")
    who_can_vote = models.TextField(blank=True, help_text="e.g. All CoCIS undergraduate students.")
    how_to_vote = models.TextField(
        help_text="Where and how to vote: polling place, times, what to bring."
    )
    commission_contact = models.CharField(
        max_length=200, blank=True, help_text="Electoral commission contact."
    )
    results_url = models.URLField(
        blank=True,
        help_text="Link to the official results once the electoral commission posts them.",
    )

    def __str__(self) -> str:
        return f"Election details: {self.event}"

    def clean(self) -> None:
        if self.event_id and self.event.type != Event.Type.ELECTIONS:
            raise ValidationError("Election details belong to an event of type Elections.")


class ElectionPosition(TimeStampedModel):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="election_positions")
    title = models.CharField(max_length=120)
    candidate_names = models.TextField(
        blank=True, help_text="One name per line. Shown in a random order."
    )
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "title"]

    def __str__(self) -> str:
        return self.title

    @property
    def candidates(self) -> list[str]:
        return [n.strip() for n in self.candidate_names.splitlines() if n.strip()]
