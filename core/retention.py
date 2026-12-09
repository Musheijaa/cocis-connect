"""Data retention (NFR-04, privacy notice): personal details in ticket, RSVP and payment records
are removed after the event's financial year plus one year; sponsor enquiries are deleted after
two years.

Money records are anonymised, not deleted: amounts, references, statuses and dates stay for the
accounts, and names, emails, phones, reg numbers, messages and provider payloads are wiped.
The financial year ends on the last day of RETENTION_FY_END_MONTH (default 6 = 30 June, Uganda's
financial year; confirm with the Treasurer and change the setting if the committee differs).
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .audit import audit

REMOVED = "Removed"
ANON_DOMAIN = "anonymised.invalid"
ENQUIRY_YEARS = 2


def _month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def last_purgeable_fy_end(today: date, fy_end_month: int | None = None) -> date:
    """The latest financial-year end E such that E + 1 year is already past.
    Records dated on or before E are due for anonymisation."""
    month = fy_end_month or settings.RETENTION_FY_END_MONTH
    try:
        ref = today.replace(year=today.year - 1)
    except ValueError:  # 29 Feb
        ref = today.replace(year=today.year - 1, day=28)
    candidate = _month_end(ref.year, month)
    if candidate >= ref:
        candidate = _month_end(ref.year - 1, month)
    return candidate


def _end_of_day(d: date) -> datetime:
    return timezone.make_aware(datetime.combine(d, time.max))


@dataclass
class RetentionReport:
    cutoff: date
    enquiry_cutoff: date
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return sum(self.counts.values())


def _querysets(cutoff_dt: datetime, enquiry_dt: datetime) -> dict:
    from events.models import RSVP, ReminderSent
    from payments.models import Donation, Payment
    from sponsors.models import SponsorEnquiry
    from tickets.models import ContributionRoster, InstallmentReminder, Order, Ticket

    anon = f"@{ANON_DOMAIN}"
    return {
        "orders": Order.objects.filter(event__ends_at__lte=cutoff_dt).exclude(email__endswith=anon),
        "tickets": Ticket.objects.filter(ticket_type__event__ends_at__lte=cutoff_dt).exclude(
            holder_name=REMOVED
        ),
        "rsvps": RSVP.objects.filter(event__ends_at__lte=cutoff_dt).exclude(email__endswith=anon),
        "roster": ContributionRoster.objects.filter(event__ends_at__lte=cutoff_dt).exclude(
            full_name=REMOVED
        ),
        "donations": Donation.objects.filter(created_at__lte=cutoff_dt).exclude(
            email__endswith=anon
        ),
        "payment_payloads": Payment.objects.filter(created_at__lte=cutoff_dt).exclude(
            raw_payload={}
        ),
        "reminder_log": ReminderSent.objects.filter(event__ends_at__lte=cutoff_dt),
        "installment_reminder_log": InstallmentReminder.objects.filter(
            order__event__ends_at__lte=cutoff_dt
        ),
        "enquiries": SponsorEnquiry.objects.filter(created_at__lte=enquiry_dt),
    }


def purge_personal_data(
    *, apply: bool = False, today: date | None = None, actor=None
) -> RetentionReport:
    today = today or timezone.localdate()
    cutoff = last_purgeable_fy_end(today)
    try:
        enquiry_cutoff = today.replace(year=today.year - ENQUIRY_YEARS)
    except ValueError:
        enquiry_cutoff = today.replace(year=today.year - ENQUIRY_YEARS, day=28)
    enquiry_cutoff -= timedelta(days=1)
    qs = _querysets(_end_of_day(cutoff), _end_of_day(enquiry_cutoff))
    report = RetentionReport(cutoff, enquiry_cutoff, {k: q.count() for k, q in qs.items()})
    if not apply or report.total == 0:
        return report
    with transaction.atomic():
        for order in qs["orders"].only("pk"):
            type(order).objects.filter(pk=order.pk).update(
                buyer_name=REMOVED,
                email=f"order-{order.pk}@{ANON_DOMAIN}",
                phone="",
                status_note="",
            )
            order.lines.update(holder_name=REMOVED, guest_name="", reg_number="")
        qs["tickets"].update(holder_name=REMOVED, guest_name="", reg_number="")
        for rsvp in qs["rsvps"].only("pk"):
            type(rsvp).objects.filter(pk=rsvp.pk).update(
                name=REMOVED, email=f"rsvp-{rsvp.pk}@{ANON_DOMAIN}", reg_number="", user=None
            )
        qs["roster"].update(full_name=REMOVED, reg_number="", email="")
        for donation in qs["donations"].only("pk"):
            type(donation).objects.filter(pk=donation.pk).update(
                name="",
                email=f"donation-{donation.pk}@{ANON_DOMAIN}",
                phone="",
                message="",
                is_anonymous=True,
            )
        qs["payment_payloads"].update(raw_payload={})
        qs["reminder_log"].delete()
        qs["installment_reminder_log"].delete()
        qs["enquiries"].delete()
        audit(
            actor,
            "retention.purged",
            object_type="retention",
            object_id=cutoff.isoformat(),
            changes={
                "cutoff": cutoff.isoformat(),
                "enquiry_cutoff": enquiry_cutoff.isoformat(),
                **report.counts,
            },
        )
    return report
