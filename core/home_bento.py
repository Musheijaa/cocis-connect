"""Data for the home page "explore" mosaic: every card shows something real (Career Week
progress, Dinner prices, the next match, recent
photos), never just an icon and a label."""

from __future__ import annotations

from datetime import datetime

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
    # The tournament event's own picture (not a gallery poster, whose text would clash).
    event = (
        tournament.series.events.published().exclude(cover_image="").first()
        if tournament.series_id
        else None
    )
    photo = event.face if event else None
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
