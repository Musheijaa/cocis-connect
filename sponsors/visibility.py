"""Where sponsor logos appear (FR-11, CW-09). Driven by SponsorTier.placement, not tier names.

- presented_by: "Presented by" on every page of the series, plus the home-page banner
- series_wide:  logo on every page of the series and on each of its event pages
- allocated:    logo only on the events listed in Sponsorship.events
- directory:    no logo; listed in the exhibitor directory
Only pledged or paid sponsorships are public.
"""

from __future__ import annotations

from events.models import Event, EventSeries

from .models import Sponsorship, SponsorTier

P = SponsorTier.Placement


def _active(series: EventSeries):
    return (
        Sponsorship.objects.filter(series=series)
        .active()
        .select_related("sponsor", "tier")
        .order_by("tier__rank", "sponsor__name")
    )


def presented_by(series: EventSeries | None) -> Sponsorship | None:
    if series is None:
        return None
    return _active(series).filter(tier__placement=P.PRESENTED_BY).first()


def logos_for(series: EventSeries | None, event: Event | None = None) -> list[Sponsorship]:
    """Logos for a series page (event=None) or an event page, biggest tier first.

    The presented-by sponsor is excluded: it's shown in its own banner.
    """
    if series is None:
        return []
    qs = _active(series).exclude(tier__placement__in=[P.PRESENTED_BY, P.DIRECTORY])
    if event is None:
        return list(qs.filter(tier__placement=P.SERIES_WIDE))
    return list(
        qs.filter(tier__placement=P.SERIES_WIDE)
        | qs.filter(tier__placement=P.ALLOCATED, events=event)
    )


def event_sponsors(event: Event) -> tuple[Sponsorship | None, list[Sponsorship]]:
    if (
        event.series_id is None
        or event.series.kind == EventSeries.Kind.ELECTIONS
        or event.type == Event.Type.ELECTIONS
    ):
        return None, []  # sponsors never appear on election pages (EL-04)
    return presented_by(event.series), logos_for(event.series, event)


def partner_groups(series: EventSeries | None) -> list[dict]:
    """FR-10: every tier, with its sponsors, benefits and slots left."""
    tiers = list(SponsorTier.objects.all())
    by_tier: dict[int, list[Sponsorship]] = {t.pk: [] for t in tiers}
    if series is not None:
        for sp in _active(series):
            by_tier[sp.tier_id].append(sp)
    return [
        {
            "tier": tier,
            "sponsorships": by_tier[tier.pk],
            "slots_left": tier.slots_left(series) if series else tier.max_slots,
        }
        for tier in tiers
    ]


def home_logo_groups(series: EventSeries | None) -> list[dict]:
    """FR-01 "sponsor logos by tier": every logo-bearing sponsor of the featured series, grouped
    by tier rank. The presented-by sponsor has its own banner; directory tiers have no logo."""
    if series is None:
        return []
    groups: dict[int, dict] = {}
    for sp in _active(series).exclude(tier__placement__in=[P.PRESENTED_BY, P.DIRECTORY]):
        groups.setdefault(sp.tier_id, {"tier": sp.tier, "sponsorships": []})
        groups[sp.tier_id]["sponsorships"].append(sp)
    return list(groups.values())
