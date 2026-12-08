"""CW-02: what's next.

get_up_next(now) returns the next published event that has not ended, preferring the
featured series: if the featured series has any published event that hasn't ended, the
earliest of those wins even if an unrelated event starts sooner (PLAN.md Q5). Otherwise
it's the earliest published event that hasn't ended, or None.
"""

from __future__ import annotations

from datetime import datetime

from django.utils import timezone

from core.models import SiteSettings

from .models import Event, EventSeries


def get_up_next(
    now: datetime | None = None, series: EventSeries | None = None, *, neutral: bool = False
) -> Event | None:
    """neutral=True leaves out election events (EL-04: never featured on Home)."""
    now = now or timezone.now()
    upcoming = (
        Event.objects.published()
        .not_ended(now)
        .select_related("series")
        .order_by("starts_at", "order_in_series", "pk")
    )
    if neutral:
        upcoming = upcoming.exclude(type=Event.Type.ELECTIONS).exclude(series__kind="elections")
    if series is not None:
        return upcoming.filter(series=series).first()
    featured_id = SiteSettings.load().featured_series_id
    if featured_id:
        featured_next = upcoming.filter(series_id=featured_id).first()
        if featured_next is not None:
            return featured_next
    return upcoming.first()
