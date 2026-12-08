"""G2 data retention: anonymise after the event's financial year + 1; enquiries after 2 years."""

from __future__ import annotations

import io
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.core.management import call_command
from django.utils import timezone

from core.models import AuditLog
from core.retention import last_purgeable_fy_end, purge_personal_data
from events.models import RSVP, ReminderSent
from payments.models import Donation, Payment
from sponsors.models import SponsorEnquiry
from tickets.models import Order, Ticket
from tickets.services import mark_order_paid
from tickets.tests.factories import make_ticket_type, order_for, paid_event

pytestmark = pytest.mark.django_db
EAT = ZoneInfo("Africa/Kampala")


@pytest.mark.parametrize(
    "today, expected",
    [
        (date(2028, 7, 1), date(2027, 6, 30)),  # FY to 30 Jun 2027 + 1 year has just passed
        (date(2028, 6, 30), date(2026, 6, 30)),  # still inside the extra year
        (date(2028, 1, 15), date(2026, 6, 30)),
        (date(2028, 2, 29), date(2026, 6, 30)),
    ],
)
def test_cutoff_dates(today, expected):
    assert last_purgeable_fy_end(today, 6) == expected


def test_cutoff_other_fy_end_month():
    assert last_purgeable_fy_end(date(2029, 1, 1), 12) == date(2027, 12, 31)


@pytest.fixture
def old_and_new(organiser, treasurer):
    """An event in FY 2026/27 (ended May 2027) and one in FY 2027/28."""
    old = paid_event(organiser, title="Old gala")
    new = paid_event(organiser, title="New gala")
    for event in (old, new):
        tt = make_ticket_type(event)
        order = order_for(event, tt, 2)
        mark_order_paid(order, actor=treasurer, reason="cash")
        RSVP.objects.create(
            event=event, name="Ann", email=f"ann-{event.pk}@example.com", reg_number="21/U/1"
        )
        ReminderSent.objects.create(event=event, recipient_email="ann@example.com", kind="3h")
        Payment.objects.create(
            provider="flutterwave",
            order=order,
            status="successful",
            raw_payload={"customer": {"email": "grace@example.com"}},
        )
    # Sell first, then move both events into the past.
    for event, month in ((old, 5), (new, 8)):
        start = datetime(2027, month, 1, 18, tzinfo=EAT)
        type(event).objects.filter(pk=event.pk).update(
            starts_at=start, ends_at=start + timedelta(hours=3)
        )
    return old, new


def test_dry_run_changes_nothing(old_and_new):
    report = purge_personal_data(today=date(2028, 7, 1))
    assert (
        report.counts["orders"] == 1
        and report.counts["tickets"] == 2
        and report.counts["rsvps"] == 1
    )
    assert not Order.objects.filter(email__endswith="anonymised.invalid").exists()


def test_apply_anonymises_old_records_only_and_keeps_money(old_and_new, career_week):
    old, new = old_and_new
    Payment.objects.update(created_at=datetime(2027, 5, 2, tzinfo=EAT))
    Payment.objects.filter(order__event=new).update(created_at=datetime(2027, 8, 2, tzinfo=EAT))
    Donation.objects.create(
        series=career_week,
        name="Bob",
        email="bob@example.com",
        amount_ugx=20_000,
        message="Go!",
        provider="manual",
        status=Donation.Status.PAID,
    )
    Donation.objects.update(created_at=datetime(2027, 1, 1, tzinfo=EAT))
    enquiry = SponsorEnquiry.objects.create(
        company="Old Co", contact_name="C", email="c@example.com"
    )
    SponsorEnquiry.objects.filter(pk=enquiry.pk).update(
        created_at=timezone.now() - timedelta(days=3 * 365)
    )
    SponsorEnquiry.objects.create(company="New Co", contact_name="D", email="d@example.com")

    report = purge_personal_data(apply=True, today=date(2028, 7, 1))

    old_order, new_order = Order.objects.get(event=old), Order.objects.get(event=new)
    assert old_order.buyer_name == "Removed" and old_order.email.endswith("@anonymised.invalid")
    assert old_order.phone == "" and old_order.total_ugx == 100_000 and old_order.status == "paid"
    assert new_order.email == "grace@example.com"
    assert set(Ticket.objects.filter(order=old_order).values_list("holder_name", flat=True)) == {
        "Removed"
    }
    assert RSVP.objects.get(event=old).email.endswith("@anonymised.invalid")
    assert RSVP.objects.get(event=new).name == "Ann"
    assert Payment.objects.get(order=old_order).raw_payload == {}
    assert Payment.objects.get(order=new_order).raw_payload != {}
    donation = Donation.objects.get()
    assert donation.name == "" and donation.message == "" and donation.amount_ugx == 20_000
    assert not ReminderSent.objects.filter(event=old).exists()
    assert list(SponsorEnquiry.objects.values_list("company", flat=True)) == ["New Co"]
    entry = AuditLog.objects.get(action="retention.purged")
    assert entry.changes["orders"] == 1 and entry.changes["enquiries"] == 1
    # Running again finds nothing new.
    assert purge_personal_data(today=date(2028, 7, 1)).total == 0
    assert report.total > 0


def test_command_is_dry_run_by_default(organiser):
    out = io.StringIO()
    call_command("purge_personal_data", stdout=out)
    assert "Dry run" in out.getvalue()
