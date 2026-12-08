from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from django.utils import timezone

from events.models import Event

EAT = ZoneInfo("Africa/Kampala")


def make_event(
    owner: Any,
    *,
    status: str = Event.Status.PUBLISHED,
    starts_in: timedelta = timedelta(days=7),
    duration: timedelta = timedelta(hours=3),
    starts_at: datetime | None = None,
    **fields: Any,
) -> Event:
    start = starts_at or (timezone.now() + starts_in)
    defaults = {
        "title": f"Event {Event.objects.count() + 1}",
        "venue": "CoCIS Main Hall",
        "summary": "A test event.",
        "type": Event.Type.TECH,
    }
    defaults.update(fields)
    co = defaults.pop("co_organisers", [])
    event = Event.objects.create(
        owner=owner,
        status=status,
        starts_at=start,
        ends_at=start + duration,
        published_at=timezone.now() if status == Event.Status.PUBLISHED else None,
        **defaults,
    )
    if co:
        event.co_organisers.set(co)
    return event
