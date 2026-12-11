"""Data for the home page "explore" mosaic: every card shows something real (Career Week
progress, Dinner prices, the next match, recent
photos), never just an icon and a label."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .models import SiteSettings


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


@dataclass(frozen=True)
class CardImage:
    """A picture shown whole at the top of a home card (posters carry their own text)."""

    image: Any
    renditions: dict
    alt: str


def _card_image(obj: Any) -> CardImage | None:
    if obj is None or not getattr(obj, "image", None):
        return None
    alt = getattr(obj, "alt_text", None) or getattr(obj, "alt", "")
    return CardImage(obj.image, obj.renditions, alt)


def dinner_tickets(series, now: datetime) -> dict | None:
    """The Dinner tickets tile: shown once the ticketing partner's module is connected."""
    if series is None:
        return None
    from programme.context import next_ticketed_event, ticket_url

    event = next_ticketed_event(series, now)
    if event is None:
        return None
    return {"event": event, "url": ticket_url(event), "image": _card_image(event.face)}


def dinner_spotlight(series, now: datetime) -> dict | None:
    """The home page's lead: the Dinner, with its instalments (bowtie) flyer, until it ends.
    The button says "Grab your ticket" once the ticketing partner sells it."""
    if series is None:
        return None
    event = getattr(series, "dinner_event", None)
    if event is None or not event.is_public or event.has_ended(now):
        return None
    from django.utils import timezone

    from programme.context import next_ticketed_event, ticket_url

    flyers = list(event.flyers.all())
    instalments = next((f for f in flyers if "instal" in f.label.lower()), None)
    flyer = instalments or (flyers[0] if flyers else None)
    days = (timezone.localdate(event.starts_at) - timezone.localdate(now)).days
    return {
        "event": event,
        "flyer": _card_image(flyer) if flyer else _card_image(event.face),
        "instalments": instalments is not None,
        "on_sale": next_ticketed_event(series, now) == event,
        "url": ticket_url(event),
        "days": max(days, 0),
    }


def next_match(now: datetime) -> dict | None:
    from football.models import Tournament
    from football.services import up_next_match

    tournament = Tournament.objects.filter(is_published=True).select_related("series").first()
    if tournament is None:
        return None
    match = up_next_match(tournament, now)
    # The tournament's latest gallery photo (e.g. the champions poster; user request), shown
    # whole above the card text; else the tournament event's cover.
    photo = None
    if tournament.series_id:
        series = tournament.series
        photo = _card_image(series.gallery_images.order_by("order", "pk").first())
        if photo is None:
            event = series.events.published().exclude(cover_image="").first()
            photo = _card_image(event.face) if event else None
    return {"tournament": tournament, "match": match, "photo": photo}


def recent_photos(limit: int = 3) -> list:
    from archive.models import GalleryImage

    return list(
        GalleryImage.objects.filter(event__status="published")
        .select_related("event")
        .order_by("-event__starts_at", "order")[:limit]
    )


def bento(featured, now: datetime) -> dict:
    return {
        "spotlight": dinner_spotlight(featured, now),
        "football": next_match(now),
        "photos": recent_photos(4),
    }
