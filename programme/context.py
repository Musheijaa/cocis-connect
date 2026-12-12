"""Shared context for every Career Week page: sub-navigation (CW-05) and action bar (CW-06)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from django.urls import reverse
from django.utils import timezone

from events.models import Event, EventSeries
from events.upnext import get_up_next


@dataclass(frozen=True)
class NavItem:
    key: str
    label: str
    url: str


@dataclass(frozen=True)
class Action:
    key: str
    label: str
    url: str
    primary: bool = False


def subnav(series: EventSeries) -> list[NavItem]:
    s = series.slug
    return [
        NavItem("overview", "Overview", reverse("programme:series", args=[s])),
        NavItem("fair", "Career Fair", reverse("programme:fair", args=[s])),
        NavItem("dinner", "Dinner & Awards", reverse("programme:dinner", args=[s])),
        NavItem("partners", "Partners", reverse("sponsors:partners")),
        NavItem("get_involved", "Get involved", reverse("programme:get_involved", args=[s])),
    ]


def next_ticketed_event(series: EventSeries, now: datetime) -> Event | None:
    """CW-06: 'Buy ticket' goes to the next event of the series whose tickets the ticketing
    partner sells (a connected embed or ticket page). We sell no tickets ourselves."""
    from django.db.models import Q

    return (
        series.public_events()
        .not_ended(now)
        .filter(ticketing__isnull=False)
        .exclude(Q(ticketing__embed_url="") & Q(ticketing__link_url=""))
        .order_by("starts_at")
        .first()
    )


def ticket_url(event: Event) -> str:
    """Where buyers get tickets: the partner's own ticket page when that is how the event is
    connected (Custospark, user decision 2026-12-12); else where the partner's embedded module
    sits, the Dinner page or the event page."""
    link = getattr(event, "ticketing", None)
    if link is not None and link.link_url and not link.embed_ready:
        return link.link_url
    series = event.series
    if series is not None and series.dinner_event_id == event.pk:
        return reverse("programme:dinner", args=[series.slug]) + "#tickets"
    return event.get_absolute_url() + "#tickets"


def action_bar(series: EventSeries, now: datetime) -> list[Action]:
    involved = reverse("programme:get_involved", args=[series.slug])
    actions = []
    ticketed = next_ticketed_event(series, now)
    if ticketed is not None:
        actions.append(Action("ticket", "Buy ticket", ticket_url(ticketed), True))
    actions += [
        Action("donate", "Donate", reverse("programme:donate", args=[series.slug])),
        Action("exhibit", "Exhibit", involved + "#exhibit"),
    ]
    return actions


def career_week_context(
    series: EventSeries, active: str, now: datetime | None = None, event: Event | None = None
) -> dict[str, Any]:
    """`event` is the Fair or Dinner on their pages, so their allocated sponsors show (CW-09)."""
    from sponsors.visibility import logos_for

    now = now or timezone.now()
    return {
        "sponsor_logos": logos_for(series, event),
        "series": series,
        "fair": series.fair_event if series.fair_event and series.fair_event.is_public else None,
        "dinner": (
            series.dinner_event if series.dinner_event and series.dinner_event.is_public else None
        ),
        "subnav": subnav(series),
        "subnav_active": active,
        "actions": [] if series.is_over(now) else action_bar(series, now),
        "series_up_next": get_up_next(now, series=series),
        "is_recap": series.is_over(now),
        "now": now,
    }
