"""FR-15 impact report: page views, RSVPs, attendance and sponsors. Totals only: no names or
emails. Tickets and money are reported on the ticketing partner's own dashboard (Custospark
Events; user decision 2026-12-12)."""

from __future__ import annotations

from dataclasses import dataclass, field

from core.pageviews import views_for
from events.models import RSVP, Event, EventSeries
from sponsors.models import Sponsorship


@dataclass
class EventFigures:
    event: Event
    page_views: int
    rsvps: int
    check_ins: int


@dataclass
class Report:
    title: str
    kind: str  # "event" | "series"
    events: list[EventFigures]
    page_views: int
    sponsors: list[Sponsorship] = field(default_factory=list)

    @property
    def rsvps(self) -> int:
        return sum(f.rsvps for f in self.events)

    @property
    def check_ins(self) -> int:
        return sum(f.check_ins for f in self.events)


def event_figures(event: Event) -> EventFigures:
    rsvps = RSVP.objects.filter(event=event)
    return EventFigures(
        event=event,
        page_views=views_for([event]),
        rsvps=rsvps.count(),
        check_ins=rsvps.filter(attended=True).count(),
    )


def event_report(event: Event) -> Report:
    figures = event_figures(event)
    sponsors = []
    if event.series_id:
        sponsors = list(
            Sponsorship.objects.active()
            .filter(series=event.series_id)
            .filter(events=event)
            .select_related("sponsor", "tier")
        )
    return Report(
        title=event.title,
        kind="event",
        events=[figures],
        page_views=figures.page_views,
        sponsors=sponsors,
    )


def series_report(series: EventSeries) -> Report:
    events = [event_figures(e) for e in series.events.published().order_by("starts_at")]
    sponsorships = Sponsorship.objects.filter(series=series)
    return Report(
        title=series.name,
        kind="series",
        events=events,
        page_views=views_for([series]) + sum(f.page_views for f in events),
        sponsors=list(
            sponsorships.active().select_related("sponsor", "tier").order_by("tier__rank")
        ),
    )
