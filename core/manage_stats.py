"""Numbers for the admin overview (/manage/). Each block is built only for the roles that may
see it; organisers get counts for their own events only. Counts and totals, no personal data,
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


def money_in_by_day(now: datetime, days: int = CHART_DAYS) -> list[Day]:
    """Money received per day (EAT): orders paid online, donations paid online, and every offline
    payment the Treasurer recorded (installments included). Never counts one payment twice."""
    from payments.models import Donation, OfflinePayment
    from tickets.models import Order

    today = timezone.localtime(now, EAT).date()
    start = today - timedelta(days=days - 1)
    since = datetime.combine(start, datetime.min.time(), EAT)
    totals = {start + timedelta(days=i): 0 for i in range(days)}
    online = ("manual", "free")
    rows: list[tuple[datetime, int]] = []
    rows += (
        Order.objects.filter(status=Order.Status.PAID, paid_at__gte=since)
        .exclude(provider__in=online)
        .values_list("paid_at", "total_ugx")
    )
    rows += (
        Donation.objects.filter(status=Donation.Status.PAID, paid_at__gte=since)
        .exclude(provider="manual")
        .values_list("paid_at", "amount_ugx")
    )
    rows += OfflinePayment.objects.filter(created_at__gte=since).values_list(
        "created_at", "amount_ugx"
    )
    for at, amount in rows:
        d = timezone.localtime(at, EAT).date()
        if d in totals:
            totals[d] += amount
    peak = max(totals.values()) or 1
    return [Day(d, a, round(a * 100 / peak)) for d, a in totals.items()]


def treasurer_block(now: datetime) -> dict[str, Any]:
    from payments.models import Donation, OfflinePayment
    from tickets.models import Order, PaymentNotice

    pending_installments = Order.objects.filter(
        pay_in_installments=True, status=Order.Status.PENDING, deposit_paid_at__isnull=False
    )
    received_on_pending = _sum(
        OfflinePayment.objects.filter(order__in=pending_installments), "amount_ugx"
    )
    chart = money_in_by_day(now)
    return {
        "tickets_paid": _sum(Order.objects.filter(status=Order.Status.PAID), "total_ugx"),
        "donations": _sum(Donation.objects.filter(status=Donation.Status.PAID), "amount_ugx"),
        "installments_received": received_on_pending,
        "installments_outstanding": _sum(pending_installments, "total_ugx") - received_on_pending,
        "installment_orders": pending_installments.count(),
        "notices": PaymentNotice.objects.filter(status=PaymentNotice.Status.PENDING).count(),
        "manual_waiting": Order.objects.filter(
            status=Order.Status.PENDING, provider="manual", deposit_paid_at__isnull=True
        ).count(),
        "chart": chart,
        "chart_total": sum(d.amount for d in chart),
    }


def _event_rows(events) -> list[dict[str, Any]]:
    from tickets.models import Ticket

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
    organiser = has_role(user, Role.ORGANISER)
    if organiser:
        mine = Event.objects.managed_by(user)
        counts = dict(mine.values_list("status").annotate(n=Count("pk", distinct=True)))
        ctx["my_counts"] = [
            (label, value, counts.get(value, 0))
            for value, label in Event.Status.choices
            if value != Event.Status.CANCELLED
        ]
        ctx["my_upcoming"] = _event_rows(
            mine.filter(status=Event.Status.PUBLISHED, ends_at__gte=now).order_by("starts_at")[:5]
        )
    if has_role(user, Role.APPROVER):
        pending = Event.objects.filter(status=Event.Status.PENDING).select_related("owner")
        ctx["pending"] = list(pending.order_by("starts_at")[:5])
        ctx["pending_count"] = pending.count()
    if has_role(user, Role.TREASURER):
        ctx["money"] = treasurer_block(now)
    if not organiser or has_role(user, Role.TREASURER):
        # The Treasurer sees every event (and its attendees, spec §4); others without events
        # of their own see what's coming up.
        ctx["upcoming"] = _event_rows(
            Event.objects.published().filter(ends_at__gte=now).order_by("starts_at")[:5]
        )
    if is_super_admin(user):
        roles = dict(
            User.objects.filter(is_active=True)
            .values_list("groups__name")
            .annotate(n=Count("pk"))
            .exclude(groups__name=None)
        )
        ctx["users"] = {
            "total": User.objects.filter(is_active=True).count(),
            "roles": sorted(roles.items()),
            "new_week": User.objects.filter(created_at__gte=now - timedelta(days=7)).count(),
        }
        ctx["activity"] = list(AuditLog.objects.select_related("actor").order_by("-at")[:8])
    ctx["next_event"] = (
        Event.objects.published().filter(starts_at__gte=now).order_by("starts_at").first()
    )
    ctx["has_any"] = bool(
        organiser or ctx.get("pending") is not None or ctx.get("money") or ctx.get("users")
    )
    return ctx
