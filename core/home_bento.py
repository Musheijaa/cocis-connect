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
    installments = any(t.allows_installments for t in types)
    # The card advertises installments, so it shows the installments flyer when there is one
    # (user request, Dec 2026); otherwise the event's face (first flyer or cover).
    flyer = event.flyers.filter(label__iexact="installments").first() if installments else None
    return {
        "event": event,
        "types": sorted(types, key=lambda t: t.price_ugx),
        "installments": installments,
        "image": _card_image(flyer) or _card_image(event.face),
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
        "cw": career_week(featured, now),
        "dinner": dinner_tickets(featured, now),
        "football": next_match(now),
        "photos": recent_photos(4),
    }
