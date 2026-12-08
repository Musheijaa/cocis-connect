"""FR-15 impact report: page views, RSVPs, tickets sold, check-ins, donations, sponsors.
Totals only: no names or emails."""

from __future__ import annotations

from dataclasses import dataclass, field

from django.db.models import Sum

from core.pageviews import views_for
from events.models import RSVP, Event, EventSeries
from payments.models import Donation
from sponsors.models import Sponsorship
from tickets.models import Order, Ticket


@dataclass
class EventFigures:
    event: Event
    page_views: int
    rsvps: int
    rsvp_attended: int
    tickets_sold: int
    tickets_checked_in: int
    ticket_revenue_ugx: int

    @property
    def check_ins(self) -> int:
        return self.rsvp_attended + self.tickets_checked_in


@dataclass
class Report:
    title: str
    kind: str  # "event" | "series"
    events: list[EventFigures]
    page_views: int
    donations_count: int = 0
    donations_ugx: int = 0
    sponsors: list[Sponsorship] = field(default_factory=list)
    sponsorship_paid_ugx: int = 0
    sponsorship_pledged_ugx: int = 0

    def _sum(self, name: str) -> int:
        return sum(getattr(f, name) for f in self.events)

    @property
    def rsvps(self) -> int:
        return self._sum("rsvps")

    @property
    def tickets_sold(self) -> int:
        return self._sum("tickets_sold")

    @property
    def check_ins(self) -> int:
        return self._sum("check_ins")

    @property
    def ticket_revenue_ugx(self) -> int:
        return self._sum("ticket_revenue_ugx")


def event_figures(event: Event) -> EventFigures:
    rsvps = RSVP.objects.filter(event=event)
    tickets = Ticket.objects.filter(
        ticket_type__event=event, is_void=False, order__status=Order.Status.PAID
    )
    revenue = Order.objects.filter(event=event, status=Order.Status.PAID).aggregate(
        t=Sum("total_ugx")
    )
    return EventFigures(
        event=event,
        page_views=views_for([event]),
        rsvps=rsvps.count(),
        rsvp_attended=rsvps.filter(attended=True).count(),
        tickets_sold=tickets.count(),
        tickets_checked_in=tickets.filter(checked_in_at__isnull=False).count(),
        ticket_revenue_ugx=revenue["t"] or 0,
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
    donations = Donation.objects.filter(series=series, status=Donation.Status.PAID)
    sponsorships = Sponsorship.objects.filter(series=series)
    paid, pledged = sponsorships.totals()
    return Report(
        title=series.name,
        kind="series",
        events=events,
        page_views=views_for([series]) + sum(f.page_views for f in events),
        donations_count=donations.count(),
        donations_ugx=donations.aggregate(t=Sum("amount_ugx"))["t"] or 0,
        sponsors=list(
            sponsorships.active().select_related("sponsor", "tier").order_by("tier__rank")
        ),
        sponsorship_paid_ugx=paid,
        sponsorship_pledged_ugx=pledged,
    )
