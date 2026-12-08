"""What an election's event page shows, and the /decides/ list. Neutral (spec EL-04 kept):
candidate names in a fresh random order on every load; no sponsors; never featured on Home."""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from typing import Any

from events.models import Event

from .models import ElectionInfo


@dataclass(frozen=True)
class PositionView:
    title: str
    candidates: list[str]


def neutral_order(items: list[Any]) -> list[Any]:
    items = list(items)
    secrets.SystemRandom().shuffle(items)
    return items


def election_context(event: Event) -> dict[str, Any] | None:
    if event.type != Event.Type.ELECTIONS:
        return None
    info = ElectionInfo.objects.filter(event=event).first()
    positions = [
        PositionView(p.title, neutral_order(p.candidates)) for p in event.election_positions.all()
    ]
    related = []
    if event.series_id:
        related = list(event.series.events.published().exclude(pk=event.pk).order_by("starts_at"))
    if info is None and not positions and not related:
        return None
    return {"info": info, "positions": positions, "related": related}


def election_events():
    """Every published elections event (newest first), for /decides/."""
    return (
        Event.objects.published()
        .filter(type=Event.Type.ELECTIONS, election_info__isnull=False)
        .select_related("series", "election_info")
        .order_by("-starts_at")
    )
