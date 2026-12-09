"""Data for the home page "explore" mosaic: every card shows something real (this month's
event days, Career Week progress, Dinner prices, the next match, open sponsor slots, recent
photos), never just an icon and a label."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from django.utils import timezone

from .models import SiteSettings


@dataclass(frozen=True)
class MiniMonth:
    label: str
    weeks: list[list[Any]]
    count: int
    url: str


def mini_month(now: datetime) -> MiniMonth:
    from django.urls import reverse

    from events.calendar import month_bounds, month_grid
    from events.models import Event

    today = timezone.localdate(now)
    start, end = month_bounds(today.year, today.month)
    events = list(
        Event.objects.published()
        .filter(starts_at__lt=end, ends_at__gt=start)
        .exclude(type=Event.Type.ELECTIONS)  # EL-04: elections aren't featured on Home
        .exclude(series__kind="elections")
    )
    return MiniMonth(
        label=today.strftime("%B %Y"),
        weeks=month_grid(today.year, today.month, events, today=today),
        count=len(events),
        url=reverse("events:calendar"),
    )


def career_week(series, now: datetime) -> dict | None:
    if series is None or series.kind != series.Kind.CAREER_WEEK:
        return None
    from programme.progress import contribution_progress, sponsorship_progress

    site = SiteSettings.load()
    bars = []
    if site.show_sponsorship_bar:
        bars.append(sponsorship_progress(series))
    if site.show_contribution_bar:
        bars.append(contribution_progress(series))
    steps = [e for e in (series.fair_event, series.dinner_event) if e is not None and e.is_public]
    return {"series": series, "steps": steps, "bars": bars}


def dinner_tickets(series, now: datetime) -> dict | None:
    if series is None:
        return None
    from programme.context import next_ticketed_event
    from tickets.services import types_on_sale

    event = next_ticketed_event(series, now)
    if event is None:
        return None
    types = [t for t in types_on_sale(event, now) if t.price_ugx]
    if not types:
        return None
    return {
        "event": event,
        "types": sorted(types, key=lambda t: t.price_ugx),
        "installments": any(t.allows_installments for t in types),
    }


def next_match(now: datetime) -> dict | None:
    from football.models import Tournament
    from football.services import up_next_match

    tournament = Tournament.objects.filter(is_published=True).select_related("series").first()
    if tournament is None:
        return None
    match = up_next_match(tournament, now)
    photo = tournament.series.gallery_images.first() if tournament.series_id else None
    return {"tournament": tournament, "match": match, "photo": photo}


def open_slots(series) -> list[dict]:
    from sponsors.visibility import partner_groups

    groups = [g for g in partner_groups(series) if g["tier"].max_slots][:3]
    for g in groups:
        g["taken"] = g["tier"].max_slots - (g["slots_left"] or 0)
        g["range"] = range(g["tier"].max_slots)
    return groups


def recent_photos(limit: int = 3) -> list:
    from archive.models import GalleryImage

    return list(
        GalleryImage.objects.filter(event__status="published")
        .select_related("event")
        .order_by("-event__starts_at", "order")[:limit]
    )


def bento(featured, now: datetime) -> dict:
    return {
        "month": mini_month(now),
        "cw": career_week(featured, now),
        "dinner": dinner_tickets(featured, now),
        "football": next_match(now),
        "slots": open_slots(featured),
        "photos": recent_photos(),
    }
