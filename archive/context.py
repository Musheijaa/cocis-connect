"""What a finished event or series shows: gallery, winners, sponsor thank-yous (FR-14)."""

from __future__ import annotations

from typing import Any

from events.models import Event, EventSeries

from .models import GalleryImage


def winners_for(event: Event) -> list[tuple[Any, list]]:
    from programme.models import AwardCategory

    out = []
    for category in AwardCategory.objects.filter(event=event).prefetch_related("nominees__project"):
        people = category.winners
        if people:
            out.append((category, people))
    return out


def past_event_extras(event: Event) -> dict[str, Any]:
    return {
        "gallery": list(GalleryImage.objects.filter(event=event)),
        "event_winners": winners_for(event),
    }


def series_gallery(series: EventSeries) -> list[GalleryImage]:
    """Photos of the series itself plus photos from its events, series photos first."""
    return list(GalleryImage.objects.filter(series=series)) + list(
        GalleryImage.objects.filter(event__series=series, event__status=Event.Status.PUBLISHED)
        .select_related("event")
        .order_by("event__starts_at", "order", "pk")
    )
