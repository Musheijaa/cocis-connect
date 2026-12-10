"""Treasurer finance figures for one series (docs/TREASURER_PLAN.md). One source for the
dashboard, the payments list, the installment tracker and the CSV exports, so the totals always
agree. Money is integer UGX; times are shown in EAT.

Counting rules:
- online: orders and donations paid through a gateway (provider not manual/free);
- offline: OfflinePayment rows with status COUNTED (pending second approval, reversed and
  reversing entries never count);
- a payment is in a series through its order's event, donation, roster entry or sponsorship.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from django.db.models import Max, Q, Sum
from django.utils import timezone

OFFLINE_PROVIDERS = ("manual", "free")
QUIET_START, QUIET_END = 21, 7  # no reminder emails 21:00-07:00 EAT


# --- Quiet hours -------------------------------------------------------------------------------


def next_allowed_send(now: datetime) -> datetime | None:
    """None if reminders may go now; otherwise the next 07:00 EAT."""
    local = timezone.localtime(now)
    if QUIET_END <= local.hour < QUIET_START:
        return None
    day = local.date() if local.hour < QUIET_END else local.date() + timedelta(days=1)
    return timezone.make_aware(datetime.combine(day, time(QUIET_END)))


# --- Payments in a series ----------------------------------------------------------------------


def offline_in_series(series: Any):
    from .models import OfflinePayment

    return OfflinePayment.objects.filter(
        Q(order__event__series=series)
        | Q(donation__series=series)
        | Q(roster_entry__event__series=series)
        | Q(sponsorship__series=series)
    )


def online_orders(series: Any):
    from tickets.models import Order

    return Order.objects.filter(event__series=series, status=Order.Status.PAID).exclude(
        provider__in=OFFLINE_PROVIDERS
    )


def online_donations(series: Any):
    from .models import Donation

    return Donation.objects.filter(series=series, status=Donation.Status.PAID).exclude(
        provider__in=OFFLINE_PROVIDERS
    )


@dataclass
class Row:
    """One line of the payments list and payments.csv."""

    at: datetime
    kind: (
        str  # Online ticket | Online donation | Installment | Offline | Sponsorship | Contribution
    )
    ref: str
    name: str
    phone: str
    email: str
    event: str
    event_id: int | None
    ticket_types: str
    ticket_type_ids: tuple[int, ...]
    method: str
    method_key: str
    amount: int
    status: str
    status_key: str
    payment_id: int | None = None  # OfflinePayment pk (for reverse/approve)
    reference: str = ""
    note: str = ""

    @property
    def counts(self) -> bool:
        return self.status_key in ("counted", "paid")


def payment_rows(series: Any) -> list[Row]:
    rows: list[Row] = []
    for o in online_orders(series).select_related("event").prefetch_related("lines__ticket_type"):
        types = {line.ticket_type for line in o.lines.all()}
        rows.append(
            Row(
                o.paid_at or o.created_at,
                "Online ticket",
                o.reference,
                o.buyer_name,
                o.phone,
                o.email,
                o.event.title,
                o.event_id,
                ", ".join(sorted(t.name for t in types)),
                tuple(t.pk for t in types),
                o.provider.title(),
                o.provider,
                o.total_ugx,
                "Paid",
                "paid",
            )
        )
    for d in online_donations(series):
        rows.append(
            Row(
                d.paid_at or d.created_at,
                "Online donation",
                d.reference,
                "" if d.is_anonymous else d.name,
                d.phone,
                d.email,
                "",
                None,
                "",
                (),
                d.provider.title(),
                d.provider,
                d.amount_ugx,
                "Paid",
                "paid",
            )
        )
    offline = (
        offline_in_series(series)
        .select_related(
            "order__event", "donation", "roster_entry__event", "sponsorship__sponsor", "recorded_by"
        )
        .prefetch_related("order__lines__ticket_type")
    )
    for p in offline:
        if p.order_id:
            o = p.order
            types = {line.ticket_type for line in o.lines.all()}
            kind = "Installment" if o.pay_in_installments else "Offline"
            ref, name, phone, email = o.reference, o.buyer_name, o.phone, o.email
            event, event_id = o.event.title, o.event_id
            tnames, tids = ", ".join(sorted(t.name for t in types)), tuple(t.pk for t in types)
        elif p.donation_id:
            d = p.donation
            kind, ref, name, phone, email = (
                "Offline donation",
                d.reference,
                d.name,
                d.phone,
                d.email,
            )
            event, event_id, tnames, tids = "", None, "", ()
        elif p.sponsorship_id:
            s = p.sponsorship
            kind, ref, name, phone, email = "Sponsorship", f"SP-{s.pk}", s.sponsor.name, "", ""
            event, event_id, tnames, tids = "", None, s.tier.name if s.tier_id else "", ()
        else:
            r = p.roster_entry
            kind, ref, name, phone, email = "Contribution", r.reg_number, r.full_name, "", ""
            event, event_id, tnames, tids = r.event.title, r.event_id, "", ()
        at = p.created_at
        if p.received_on:
            at = timezone.make_aware(datetime.combine(p.received_on, time(12)))
        rows.append(
            Row(
                at,
                kind,
                ref,
                name,
                phone,
                email,
                event,
                event_id,
                tnames,
                tids,
                p.get_method_display(),
                p.method,
                p.amount_ugx,
                p.get_status_display(),
                p.status,
                payment_id=p.pk,
                reference=p.reference,
                note=p.reason or p.note,
            )
        )
    rows.sort(key=lambda r: r.at, reverse=True)
    return rows


def filter_rows(rows: list[Row], params: Any) -> list[Row]:
    """Filters: from/to (dates, EAT), event, ticket_type, method, status; q searches name,
    phone, email and order ref."""

    def d(key: str) -> date | None:
        try:
            return date.fromisoformat(params.get(key, ""))
        except ValueError:
            return None

    start, end = d("from"), d("to")
    event = params.get("event", "")
    ttype = params.get("ticket_type", "")
    method = params.get("method", "")
    status = params.get("status", "")
    q = params.get("q", "").strip().lower()
    out = []
    for r in rows:
        day = timezone.localtime(r.at).date()
        if start and day < start or end and day > end:
            continue
        if event and str(r.event_id) != event:
            continue
        if ttype.isdigit() and int(ttype) not in r.ticket_type_ids:
            continue
        if method and r.method_key != method:
            continue
        if status and r.status_key != status:
            continue
        if q and not any(
            q in (v or "").lower() for v in (r.name, r.phone, r.email, r.ref, r.reference)
        ):
            continue
        out.append(r)
    return out


# --- Dashboard ---------------------------------------------------------------------------------


@dataclass
class TierRow:
    name: str
    slots: str
    pledged: int
    paid: int

    @property
    def paid_percent(self) -> int:
        """Share of the pledge paid, for the dashboard bar (0-100)."""
        return min(round(self.paid * 100 / self.pledged), 100) if self.pledged else 0


def sponsorship_paid(sp: Any) -> int:
    """Money in for a sponsorship: counted payments, or the full amount for a sponsorship marked
    paid before payments were recorded one by one."""
    counted = sp.payments.counted().aggregate(t=Sum("amount_ugx"))["t"] or 0
    if sp.status == sp.Status.PAID:
        return max(counted, sp.amount_ugx)
    return counted


def installment_orders(series: Any):
    from tickets.models import Order

    return (
        Order.objects.filter(event__series=series, pay_in_installments=True)
        .exclude(status__in=[Order.Status.CANCELLED, Order.Status.REFUNDED, Order.Status.FAILED])
        .select_related("event")
    )


def outstanding_total(series: Any) -> int:
    """Balances still owed on installment orders whose seat is held or part-paid."""
    from tickets.models import Order

    total = 0
    for o in installment_orders(series).filter(status=Order.Status.PENDING):
        received = o.offline_payments.counted().aggregate(t=Sum("amount_ugx"))["t"] or 0
        if received or o.deposit_paid_at:
            total += max(o.total_ugx - received, 0)
    return total


def dashboard(series: Any) -> dict[str, Any]:
    from sponsors.models import Sponsorship, SponsorTier
    from tickets.contributions import summary
    from tickets.models import Order, PaymentNotice, Ticket

    from .models import Donation, OfflinePayment

    online = (online_orders(series).aggregate(t=Sum("total_ugx"))["t"] or 0) + (
        online_donations(series).aggregate(t=Sum("amount_ugx"))["t"] or 0
    )
    offline = offline_in_series(series).counted().aggregate(t=Sum("amount_ugx"))["t"] or 0
    sponsorships = list(
        Sponsorship.objects.filter(series=series)
        .exclude(status=Sponsorship.Status.CANCELLED)
        .select_related("tier", "sponsor")
    )
    tiers = []
    for tier in SponsorTier.objects.order_by("rank"):
        mine = [s for s in sponsorships if s.tier_id == tier.pk]
        used = sum(1 for s in mine if s.status != Sponsorship.Status.ENQUIRY)
        tiers.append(
            TierRow(
                tier.name,
                f"{used}/{tier.max_slots}" if tier.max_slots else str(used),
                sum(s.amount_ugx for s in mine if s.status != Sponsorship.Status.ENQUIRY),
                sum(sponsorship_paid(s) for s in mine),
            )
        )
    pledged = sum(t.pledged for t in tiers)
    sp_paid = sum(t.paid for t in tiers)
    from programme.progress import _target

    target = _target(series, "sponsorship_target_ugx")  # sum of the events' targets
    dinner = series.dinner_event
    contrib = summary(dinner) if dinner and dinner.contribution_target_ugx else None
    return {
        "series": series,
        "tickets_sold": Ticket.objects.filter(
            ticket_type__event__series=series, is_void=False, order__status=Order.Status.PAID
        ).count(),
        "online": online,
        "offline": offline,
        "collected": online + offline,
        "online_percent": round(online * 100 / (online + offline)) if online + offline else 0,
        "outstanding": outstanding_total(series),
        "donations": Donation.objects.filter(series=series, status=Donation.Status.PAID).aggregate(
            t=Sum("amount_ugx")
        )["t"]
        or 0,
        "sp_pledged": pledged,
        "sp_paid": sp_paid,
        "sp_target": target,
        "sp_percent": min(round(sp_paid * 100 / target), 100) if target else 0,
        "tiers": tiers,
        "contrib": contrib,
        "pending_approval": offline_in_series(series)
        .filter(status=OfflinePayment.Status.PENDING_APPROVAL)
        .count(),
        "notices": PaymentNotice.objects.filter(
            order__event__series=series, status=PaymentNotice.Status.PENDING
        ).count(),
    }


# --- Installment tracker -----------------------------------------------------------------------


@dataclass
class TrackerRow:
    order: Any
    ticket_types: str
    price: int
    paid: int
    balance: int
    percent: int
    last_paid: date | None
    days_left: int | None
    reminders: int
    state: str  # not_started | partial | cleared | overdue

    STATES = {
        "not_started": "Not started",
        "partial": "Part-paid",
        "cleared": "Cleared",
        "overdue": "Overdue",
    }

    @property
    def state_label(self) -> str:
        return self.STATES[self.state]


def tracker_rows(series: Any, now: datetime | None = None) -> list[TrackerRow]:
    from tickets.models import Order

    now = now or timezone.now()
    today = timezone.localdate(now)
    rows = []
    orders = installment_orders(series).prefetch_related("lines__ticket_type", "reminders")
    for o in orders.annotate(
        last=Max("offline_payments__received_on", filter=Q(offline_payments__status="counted"))
    ):
        paid = o.offline_payments.counted().aggregate(t=Sum("amount_ugx"))["t"] or 0
        if o.status == Order.Status.PAID:
            paid = max(paid, o.total_ugx)
        balance = max(o.total_ugx - paid, 0)
        due = timezone.localdate(o.balance_due_at) if o.balance_due_at else None
        if balance == 0:
            state = "cleared"
        elif due and due < today:
            state = "overdue"
        elif paid == 0:
            state = "not_started"
        else:
            state = "partial"
        rows.append(
            TrackerRow(
                o,
                ", ".join(sorted({line.ticket_type.name for line in o.lines.all()})),
                o.total_ugx,
                paid,
                balance,
                round(paid * 100 / o.total_ugx) if o.total_ugx else 100,
                o.last,
                (due - today).days if due else None,
                len(o.reminders.all()),
                state,
            )
        )
    order = {"overdue": 0, "partial": 1, "not_started": 2, "cleared": 3}
    rows.sort(key=lambda r: (order[r.state], r.days_left if r.days_left is not None else 9999))
    return rows


def send_manual_reminders(
    orders: list[Any], actor: Any, now: datetime | None = None
) -> tuple[int, int]:
    """Bulk "Send reminder" from the tracker. Logged as kind=manual in ReminderLog, at most once
    per order per day; inside quiet hours the email waits in the outbox until 07:00 EAT.
    Returns (sent, skipped)."""
    from django.db import IntegrityError, transaction

    from core.audit import audit
    from core.emails import queue_email
    from tickets.installments import reveal
    from tickets.models import Order, ReminderLog

    now = now or timezone.now()
    later = next_allowed_send(now)
    sent = skipped = 0
    for order in orders:
        if order.status != Order.Status.PENDING or not order.pay_in_installments:
            skipped += 1
            continue
        try:
            with transaction.atomic():
                ReminderLog.objects.create(
                    order=order,
                    kind=ReminderLog.MANUAL,
                    sent_on=timezone.localdate(now),
                    sent_by=actor,
                )
        except IntegrityError:
            skipped += 1
            continue
        received = order.amount_received_ugx
        queue_email(
            order.email,
            f"Reminder: balance for {order.event.title} ({order.reference})",
            "tickets/emails/installment_reminder",
            {
                "order": order,
                "kind": "manual",
                "received": received,
                "balance": max(order.total_ugx - received, 0),
                "days_left": (
                    max((order.balance_due_at - now).days, 0) if order.balance_due_at else None
                ),
                "reveal": reveal(order, received),
            },
            send_after=later,
        )
        audit(
            actor,
            "order.reminder_sent",
            order,
            changes={"kind": "manual", "queued_until": str(later or "")},
        )
        sent += 1
    return sent, skipped


# --- Daily summary for the Treasurers ----------------------------------------------------------


def digest_figures(day: date) -> dict[str, Any]:
    """Money received on `day` (EAT), the total still owed, and orders that became overdue."""
    from tickets.models import Order

    from .models import Donation, OfflinePayment

    start = timezone.make_aware(datetime.combine(day, time.min))
    end = start + timedelta(days=1)
    online = (
        Order.objects.filter(status=Order.Status.PAID, paid_at__gte=start, paid_at__lt=end)
        .exclude(provider__in=OFFLINE_PROVIDERS)
        .aggregate(t=Sum("total_ugx"))["t"]
        or 0
    ) + (
        Donation.objects.filter(status=Donation.Status.PAID, paid_at__gte=start, paid_at__lt=end)
        .exclude(provider__in=OFFLINE_PROVIDERS)
        .aggregate(t=Sum("amount_ugx"))["t"]
        or 0
    )
    offline_qs = OfflinePayment.objects.counted().filter(received_on=day)
    offline = offline_qs.aggregate(t=Sum("amount_ugx"))["t"] or 0
    pending = Order.objects.filter(status=Order.Status.PENDING, pay_in_installments=True)
    outstanding = 0
    for o in pending:
        received = o.offline_payments.counted().aggregate(t=Sum("amount_ugx"))["t"] or 0
        if received or o.deposit_paid_at:
            outstanding += max(o.total_ugx - received, 0)
    overdue = [
        o
        for o in pending.filter(balance_due_at__gte=start, balance_due_at__lt=end).select_related(
            "event"
        )
        if o.balance_ugx > 0
    ]
    return {
        "day": day,
        "online": online,
        "offline": offline,
        "offline_count": offline_qs.count(),
        "collected": online + offline,
        "outstanding": outstanding,
        "newly_overdue": overdue,
    }


def send_finance_digest(now: datetime | None = None) -> bool:
    """Once a day from 07:00 EAT (called by send_reminders every 15 minutes): yesterday's
    collections, the outstanding total and newly overdue tickets, to every Treasurer."""
    from django.db import IntegrityError, transaction

    from core.emails import queue_email
    from tickets.models import FinanceDigest

    from .services import treasurer_emails

    now = now or timezone.now()
    local = timezone.localtime(now)
    if local.hour < QUIET_END:
        return False
    to = treasurer_emails()
    if not to:
        return False
    try:
        with transaction.atomic():
            FinanceDigest.objects.create(day=local.date())
    except IntegrityError:
        return False
    figures = digest_figures(local.date() - timedelta(days=1))
    queue_email(
        to,
        f"Money summary for {figures['day']:%a %d %b}: {figures['collected']:,} UGX received",
        "payments/emails/finance_digest",
        figures,
    )
    return True
