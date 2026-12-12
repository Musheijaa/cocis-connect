"""Where partner logos appear (FR-11, CW-09), driven by SponsorTier.placement.

The public site shows partners without tiers (user decision, Dec 2026: no tier names,
no size differences, no "Presented by"). Tiers stay in the admin for the Super-admin.
- presented_by and series_wide: logo on every page of the series and its events
- allocated: logo only on the events listed in Sponsorship.events
- directory: no logo; listed in the exhibitor directory
Only pledged or paid sponsorships are public. Partners are listed alphabetically.
"""

from __future__ import annotations

from events.models import Event, EventSeries

from .models import Sponsor, Sponsorship, SponsorTier

P = SponsorTier.Placement
SERIES_WIDE = [P.PRESENTED_BY, P.SERIES_WIDE]


def _active(series: EventSeries):
    return (
        Sponsorship.objects.filter(series=series)
        .active()
        .select_related("sponsor", "tier")
        .order_by("sponsor__name")
    )


def logos_for(series: EventSeries | None, event: Event | None = None) -> list[Sponsorship]:
    """Partner logos for a series page (event=None) or an event page, alphabetical."""
    if series is None:
        return []
    qs = _active(series).exclude(tier__placement=P.DIRECTORY)
    if event is None:
        return list(qs.filter(tier__placement__in=SERIES_WIDE))
    return list(
        (
            qs.filter(tier__placement__in=SERIES_WIDE)
            | qs.filter(tier__placement=P.ALLOCATED, events=event)
        ).distinct()
    )


def event_sponsors(event: Event) -> list[Sponsorship]:
    if (
        event.series_id is None
        or event.series.kind == EventSeries.Kind.ELECTIONS
        or event.type == Event.Type.ELECTIONS
    ):
        return []  # sponsors never appear on election pages (EL-04)
    return logos_for(event.series, event)


def partner_list(series: EventSeries | None) -> list[Sponsor]:
    """FR-10 (as changed): every partner of the series, once each, alphabetical. Exhibitors
    (directory placement) have their own directory and are not listed here."""
    if series is None:
        return []
    seen: dict[int, Sponsor] = {}
    for sp in _active(series).exclude(tier__placement=P.DIRECTORY):
        seen.setdefault(sp.sponsor_id, sp.sponsor)
    return list(seen.values())
