"""Data retention (NFR-04, privacy notice): personal details in RSVP records are removed after
the event's financial year plus one year; sponsor enquiries are deleted after two years.
Tickets and money are held by the ticketing partner (Custospark Events), not here.

The financial year ends on the last day of RETENTION_FY_END_MONTH (default 6 = 30 June, Uganda's
financial year; change the setting if the committee differs).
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
    from sponsors.models import SponsorEnquiry

    anon = f"@{ANON_DOMAIN}"
    return {
        "rsvps": RSVP.objects.filter(event__ends_at__lte=cutoff_dt).exclude(email__endswith=anon),
        "reminder_log": ReminderSent.objects.filter(event__ends_at__lte=cutoff_dt),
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
        for rsvp in qs["rsvps"].only("pk"):
            type(rsvp).objects.filter(pk=rsvp.pk).update(
                name=REMOVED, email=f"rsvp-{rsvp.pk}@{ANON_DOMAIN}", reg_number="", user=None
            )
        qs["reminder_log"].delete()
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
