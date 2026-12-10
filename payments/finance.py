"""Treasurer finance figures for one series (docs/TREASURER_PLAN.md). One source for the
dashboard, the payments list and the CSV exports, so the totals always agree. Money is integer
UGX; times are shown in EAT.

Ticket money is handled by the ticketing partner (ticketing app): it is shown from their sales
reports and never mixed into the payments recorded here.

Counting rules:
- online: donations paid through a gateway (provider not manual/free);
- offline: OfflinePayment rows with status COUNTED (pending second approval, reversed and
  reversing entries never count);
- a payment is in a series through its donation or sponsorship.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from django.db.models import Q, Sum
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

    return OfflinePayment.objects.filter(Q(donation__series=series) | Q(sponsorship__series=series))


def online_donations(series: Any):
    from .models import Donation

    return Donation.objects.filter(series=series, status=Donation.Status.PAID).exclude(
        provider__in=OFFLINE_PROVIDERS
    )


@dataclass
class Row:
    """One line of the payments list and payments.csv."""

    at: datetime
    kind: str  # Online donation | Offline donation | Sponsorship
    ref: str
    name: str
    phone: str
    email: str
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
    for d in online_donations(series):
        rows.append(
            Row(
                d.paid_at or d.created_at,
                "Online donation",
                d.reference,
                "" if d.is_anonymous else d.name,
                d.phone,
                d.email,
                d.provider.title(),
                d.provider,
                d.amount_ugx,
                "Paid",
                "paid",
            )
        )
    offline = offline_in_series(series).select_related(
        "donation", "sponsorship__sponsor", "recorded_by"
    )
    for p in offline:
        if p.donation_id:
            d = p.donation
            kind, ref, name, phone, email = (
                "Offline donation",
                d.reference,
                d.name,
                d.phone,
                d.email,
            )
        else:
            sp = p.sponsorship
            kind, ref, name, phone, email = "Sponsorship", f"SP-{sp.pk}", sp.sponsor.name, "", ""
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
    """Filters: from/to (dates, EAT), method, status; q searches name, phone, email and
    reference."""

    def d(key: str) -> date | None:
        try:
            return date.fromisoformat(params.get(key, ""))
        except ValueError:
            return None

    start, end = d("from"), d("to")
    method = params.get("method", "")
    status = params.get("status", "")
    q = params.get("q", "").strip().lower()
    out = []
    for r in rows:
        day = timezone.localtime(r.at).date()
        if start and day < start or end and day > end:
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


def partner_tickets(series: Any) -> list[tuple[Any, Any]]:
    """(event, ticketing summary) for each event in the series sold by the ticketing partner."""
    from ticketing.models import TicketingLink
    from ticketing.services import summary

    links = TicketingLink.objects.filter(event__series=series).select_related("event")
    return [(link.event, summary(link)) for link in links.order_by("event__starts_at")]


def dashboard(series: Any) -> dict[str, Any]:
    from sponsors.models import Sponsorship, SponsorTier

    from .models import Donation, OfflinePayment

    online = online_donations(series).aggregate(t=Sum("amount_ugx"))["t"] or 0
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
    tickets = partner_tickets(series)
    return {
        "series": series,
        "tickets": tickets,
        "tickets_received": sum(t.received_ugx for _, t in tickets),
        "tickets_owed": sum(t.owed_ugx for _, t in tickets),
        "online": online,
        "offline": offline,
        "collected": online + offline,
        "online_percent": round(online * 100 / (online + offline)) if online + offline else 0,
        "donations": Donation.objects.filter(series=series, status=Donation.Status.PAID).aggregate(
            t=Sum("amount_ugx")
        )["t"]
        or 0,
        "sp_pledged": pledged,
        "sp_paid": sp_paid,
        "sp_target": target,
        "sp_percent": min(round(sp_paid * 100 / target), 100) if target else 0,
        "tiers": tiers,
        "pending_approval": offline_in_series(series)
        .filter(status=OfflinePayment.Status.PENDING_APPROVAL)
        .count(),
    }


# --- Daily summary for the Treasurers ----------------------------------------------------------


def digest_figures(day: date) -> dict[str, Any]:
    """Money recorded here on `day` (EAT): online donations and offline payments. Ticket money
    is reported by the ticketing partner and shown on its own page."""
    from .models import Donation, OfflinePayment

    start = timezone.make_aware(datetime.combine(day, time.min))
    end = start + timedelta(days=1)
    online = (
        Donation.objects.filter(status=Donation.Status.PAID, paid_at__gte=start, paid_at__lt=end)
        .exclude(provider__in=OFFLINE_PROVIDERS)
        .aggregate(t=Sum("amount_ugx"))["t"]
        or 0
    )
    offline_qs = OfflinePayment.objects.counted().filter(received_on=day)
    offline = offline_qs.aggregate(t=Sum("amount_ugx"))["t"] or 0
    return {
        "day": day,
        "online": online,
        "offline": offline,
        "offline_count": offline_qs.count(),
        "collected": online + offline,
    }


def send_finance_digest(now: datetime | None = None) -> bool:
    """Once a day from 07:00 EAT (called by send_reminders every 15 minutes): yesterday's
    collections, to every Treasurer."""
    from django.db import IntegrityError, transaction

    from core.emails import queue_email

    from .models import FinanceDigest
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
