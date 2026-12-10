"""Numbers for the admin overview (/manage/). Each block is built only for the roles that may
see it: the Treasurer sees the Dinner only, the Super-admin the whole site (no money),
organisers counts for their own events only. Counts and totals, no personal data,
except the recent-activity list, which is for the Super-admin."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from django.db.models import Count, Sum
from django.utils import timezone

from accounts.roles import Role, has_role, is_super_admin

EAT = ZoneInfo("Africa/Kampala")
CHART_DAYS = 14


@dataclass(frozen=True)
class Day:
    day: date
    amount: int
    height: int  # bar height, 0-100 (% of the busiest day)


def _sum(qs, field: str) -> int:
    return qs.aggregate(t=Sum(field))["t"] or 0


def money_in_by_day(now: datetime, event: Any = None, days: int = CHART_DAYS) -> list[Day]:
    """Money received per day (EAT): orders paid online and every offline payment the Treasurer
    recorded (installments and roster contributions included); with no event, donations too.
    Never counts one payment twice."""
    from django.db.models import Q

    from payments.models import Donation, OfflinePayment
    from tickets.models import Order

    today = timezone.localtime(now, EAT).date()
    start = today - timedelta(days=days - 1)
    since = datetime.combine(start, datetime.min.time(), EAT)
    totals = {start + timedelta(days=i): 0 for i in range(days)}
    orders = Order.objects.filter(status=Order.Status.PAID, paid_at__gte=since).exclude(
        provider__in=("manual", "free")
    )
    offline = OfflinePayment.objects.counted().filter(created_at__gte=since)
    rows: list[tuple[datetime, int]] = []
    if event is not None:
        orders = orders.filter(event=event)
        offline = offline.filter(Q(order__event=event) | Q(roster_entry__event=event))
    else:
        rows += (
            Donation.objects.filter(status=Donation.Status.PAID, paid_at__gte=since)
            .exclude(provider="manual")
            .values_list("paid_at", "amount_ugx")
        )
    rows += orders.values_list("paid_at", "total_ugx")
    rows += offline.values_list("created_at", "amount_ugx")
    for at, amount in rows:
        d = timezone.localtime(at, EAT).date()
        if d in totals:
            totals[d] += amount
    peak = max(totals.values()) or 1
    return [Day(d, a, round(a * 100 / peak)) for d, a in totals.items()]


def the_dinner() -> Any:
    """The Dinner the Treasurer looks after: the featured series' Dinner, else the latest Career
    Week with one, else the next event with a contribution target."""
    from core.models import SiteSettings
    from events.models import Event, EventSeries

    featured = SiteSettings.load().featured_series
    if featured and featured.dinner_event_id:
        return featured.dinner_event
    series = EventSeries.objects.filter(dinner_event__isnull=False).order_by("-year").first()
    if series:
        return series.dinner_event
    return (
        Event.objects.filter(contribution_target_ugx__isnull=False).order_by("-starts_at").first()
    )


def dinner_block(now: datetime) -> dict[str, Any] | None:
    """The Treasurer's overview: money and seats for the Dinner only (user decision)."""
    from payments.models import OfflinePayment
    from tickets.contributions import summary
    from tickets.models import Order, PaymentNotice, Ticket, TicketType

    event = the_dinner()
    if event is None:
        return None
    orders = Order.objects.filter(event=event)
    paid = orders.filter(status=Order.Status.PAID)
    installments = orders.filter(
        pay_in_installments=True, status=Order.Status.PENDING, deposit_paid_at__isnull=False
    )
    received = OfflinePayment.objects.counted().filter(order__in=installments).total()
    tickets = Ticket.objects.filter(ticket_type__event=event, is_void=False, order__status="paid")
    types = []
    for tt in TicketType.objects.filter(event=event).order_by("price_ugx"):
        sold = tickets.filter(ticket_type=tt).count()
        types.append(
            {
                "type": tt,
                "sold": sold,
                "left": None if tt.quantity_total is None else max(tt.quantity_total - sold, 0),
            }
        )
    contrib = summary(event) if event.contribution_target_ugx else None
    chart = money_in_by_day(now, event)
    days_to_go = (
        timezone.localtime(event.starts_at, EAT).date() - timezone.localtime(now, EAT).date()
    ).days
    return {
        "event": event,
        "days_to_go": days_to_go,
        "notices": PaymentNotice.objects.filter(
            order__event=event, status=PaymentNotice.Status.PENDING
        ).count(),
        "tickets_paid": _sum(paid, "total_ugx"),
        "seats": tickets.count(),
        "checked_in": tickets.filter(checked_in_at__isnull=False).count(),
        "installments_received": received,
        "installments_outstanding": _sum(installments, "total_ugx") - received,
        "installment_orders": installments.count(),
        "manual_waiting": orders.filter(
            status=Order.Status.PENDING, provider="manual", deposit_paid_at__isnull=True
        ).count(),
        "types": types,
        "contrib": contrib,
        "chart": chart,
        "chart_total": sum(d.amount for d in chart),
    }


def site_block(now: datetime) -> dict[str, Any]:
    """The Super-admin's overview: the whole site, no money (user decision)."""
    from core.models import PageView
    from events.models import RSVP, Event
    from football.models import Match, Tournament
    from sponsors.models import Sponsor, SponsorEnquiry
    from tickets.models import Ticket

    week_ago = timezone.localtime(now, EAT).date() - timedelta(days=6)
    counts = dict(Event.objects.values_list("status").annotate(n=Count("pk")))
    views = PageView.objects.filter(date__gte=week_ago)
    top = list(
        views.filter(object_type="events.event")
        .values("object_id")
        .annotate(n=Sum("count"))
        .order_by("-n")[:5]
    )
    titles = dict(
        Event.objects.filter(pk__in=[t["object_id"] for t in top]).values_list("pk", "title")
    )
    slugs = dict(
        Event.objects.filter(pk__in=[t["object_id"] for t in top]).values_list("pk", "slug")
    )
    tournament = Tournament.objects.order_by("-year").first()
    football = None
    if tournament:
        matches = tournament.matches.all()
        football = {
            "tournament": tournament,
            "played": matches.filter(status=Match.Status.FULL_TIME).count(),
            "total": matches.count(),
        }
        football["percent"] = (
            round(football["played"] * 100 / football["total"]) if football["total"] else 0
        )
    return {
        "published_upcoming": Event.objects.published().filter(ends_at__gte=now).count(),
        "past": Event.objects.published().filter(ends_at__lt=now).count(),
        "drafts": counts.get(Event.Status.DRAFT, 0),
        "pending": counts.get(Event.Status.PENDING, 0),
        "views_week": _sum(views, "count"),
        "top_pages": [
            {
                "title": titles.get(t["object_id"], "Event"),
                "slug": slugs.get(t["object_id"]),
                "views": t["n"],
                # Bar length relative to the most viewed page (the list is sorted).
                "percent": round(t["n"] * 100 / top[0]["n"]) if top[0]["n"] else 0,
            }
            for t in top
        ],
        "rsvps": RSVP.objects.count(),
        "tickets": Ticket.objects.filter(is_void=False, order__status="paid").count(),
        "sponsors": Sponsor.objects.count(),
        "enquiries": SponsorEnquiry.objects.filter(handled=False).count(),
        "football": football,
    }


def _event_rows(events, user: Any = None) -> list[dict[str, Any]]:
    from tickets.models import Ticket
    from tickets.permissions import can_check_in

    rows = []
    for e in events.annotate(
        rsvp_count=Count("rsvps", distinct=True),
    ):
        tickets = Ticket.objects.filter(ticket_type__event=e, is_void=False, order__status="paid")
        rows.append(
            {
                "event": e,
                "rsvps": e.rsvp_count,
                "tickets": tickets.count(),
                "checked_in": tickets.filter(checked_in_at__isnull=False).count(),
                "can_check_in": user is not None and can_check_in(user, e),
            }
        )
    return rows


TITLES = {"dr", "mr", "mrs", "ms", "miss", "prof", "eng", "hon", "rev"}


def greeting_name(full_name: str) -> str:
    """First name for the greeting, skipping titles ("Dr Amina Approver" -> "Amina")."""
    for word in full_name.split():
        if word.rstrip(".").lower() not in TITLES:
            return word
    return "there"


def overview(user: Any, now: datetime | None = None) -> dict[str, Any]:
    from accounts.models import User
    from core.models import AuditLog
    from events.models import Event

    now = now or timezone.now()
    ctx: dict[str, Any] = {"now": now}
    ctx["greeting_name"] = greeting_name(getattr(user, "full_name", "") or "")
    admin = is_super_admin(user)
    # Super-admin: the whole site, not the Dinner. Treasurer: the Dinner only.
    treasurer = has_role(user, Role.TREASURER) and not admin
    organiser = has_role(user, Role.ORGANISER) and not treasurer and not admin
    if organiser:
        mine = Event.objects.managed_by(user)
        counts = dict(mine.values_list("status").annotate(n=Count("pk", distinct=True)))
        ctx["my_counts"] = [
            (label, value, counts.get(value, 0))
            for value, label in Event.Status.choices
            if value != Event.Status.CANCELLED
        ]
        ctx["my_upcoming"] = _event_rows(
            mine.filter(status=Event.Status.PUBLISHED, ends_at__gte=now).order_by("starts_at")[:5],
            user,
        )
    if has_role(user, Role.APPROVER) or admin:
        pending = Event.objects.filter(status=Event.Status.PENDING).select_related("owner")
        ctx["pending"] = list(pending.order_by("starts_at")[:5])
        ctx["pending_count"] = pending.count()
        from events.permissions import can_approve_events

        ctx["can_approve"] = can_approve_events(user)
    if treasurer:
        ctx["dinner"] = dinner_block(now)
    if admin:
        ctx["site"] = site_block(now)
    if not organiser and not treasurer:
        ctx["upcoming"] = _event_rows(
            Event.objects.published().filter(ends_at__gte=now).order_by("starts_at")[:5], user
        )
    if admin:
        roles = dict(
            User.objects.filter(is_active=True)
            .values_list("groups__name")
            .annotate(n=Count("pk"))
            .exclude(groups__name=None)
        )
        ctx["users"] = {
            "total": User.objects.filter(is_active=True).count(),
            "roles": [
                ("Super-admin", User.objects.filter(is_active=True, is_superuser=True).count())
            ]
            + sorted(roles.items()),
            "new_week": User.objects.filter(created_at__gte=now - timedelta(days=7)).count(),
        }
        ctx["activity"] = list(AuditLog.objects.select_related("actor").order_by("-at")[:8])
    ctx["next_event"] = (
        Event.objects.published().filter(starts_at__gte=now).order_by("starts_at").first()
    )
    ctx["has_any"] = bool(organiser or treasurer or admin or ctx.get("pending") is not None)
    return ctx
