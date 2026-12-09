"""Offline payments, refunds, contributions (FR-08) and donations."""

from __future__ import annotations

from datetime import datetime

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from freezegun import freeze_time

from core.models import AuditLog
from payments.models import Donation, OfflinePayment
from payments.services import record_offline_payment
from programme.progress import contributions_collected
from programme.tests.conftest import EAT
from tickets import contributions
from tickets.models import ContributionRoster, Order
from tickets.tests.factories import make_ticket_type, order_for, paid_event

pytestmark = pytest.mark.django_db
NOW = datetime(2027, 2, 1, 12, tzinfo=EAT)


@pytest.fixture(autouse=True)
def frozen():
    with freeze_time(NOW, tick=True):
        yield


@pytest.fixture
def manual_order(organiser):
    event = paid_event(organiser)
    return order_for(event, make_ticket_type(event, price_ugx=40_000, quantity_total=5), 2)


def test_payments_area_is_treasurer_only(client, organiser, approver, treasurer, manual_order):
    urls = [
        reverse("payments_manage:dashboard"),
        reverse("payments_manage:order", args=[manual_order.reference]),
        reverse("payments_manage:donations"),
    ]
    for user in (organiser, approver):
        client.force_login(user)
        assert all(client.get(u).status_code == 403 for u in urls)
    client.force_login(treasurer)
    assert all(client.get(u).status_code == 200 for u in urls)


def test_offline_payment_marks_order_paid_when_covered(client, treasurer, manual_order):
    client.force_login(treasurer)
    url = reverse("payments_manage:order", args=[manual_order.reference])
    client.post(url, {"amount_ugx": 30_000, "method": "momo", "note": "part"})
    manual_order.refresh_from_db()
    assert manual_order.status == Order.Status.PENDING
    client.post(url, {"amount_ugx": 50_000, "method": "cash"})
    manual_order.refresh_from_db()
    assert manual_order.status == Order.Status.PAID and manual_order.tickets.count() == 2
    assert AuditLog.objects.filter(action="offline_payment.recorded").count() == 2
    assert AuditLog.objects.filter(action="order.paid", actor=treasurer).exists()


def test_expired_manual_order_checks_stock(treasurer, organiser):
    from datetime import timedelta

    from tickets.services import PurchaseError

    event = paid_event(organiser)
    tt = make_ticket_type(event, price_ugx=10_000, quantity_total=1)
    late = order_for(event, tt, 1)
    with freeze_time(NOW + timedelta(hours=73)):
        order_for(event, tt, 1, buyer={"name": "B", "email": "b@example.com", "phone": "1"})
        with pytest.raises(PurchaseError, match="hold expired"):
            record_offline_payment(actor=treasurer, order=late, amount_ugx=10_000, method="cash")
        record_offline_payment(
            actor=treasurer, order=late, amount_ugx=10_000, method="cash", allow_oversell=True
        )
    late.refresh_from_db()
    assert late.status == Order.Status.PAID


def test_refund_voids_tickets_and_is_audited(client, treasurer, manual_order):
    record_offline_payment(actor=treasurer, order=manual_order, amount_ugx=80_000, method="bank")
    client.force_login(treasurer)
    client.post(
        reverse("payments_manage:refund", args=[manual_order.reference]), {"note": "event clash"}
    )
    manual_order.refresh_from_db()
    assert manual_order.status == Order.Status.REFUNDED
    assert all(t.is_void for t in manual_order.tickets.all())
    assert AuditLog.objects.filter(action="order.refunded", actor=treasurer).exists()


def test_contribution_totals_online_plus_offline(client, career_week, treasurer, bars_on):
    dinner = career_week.dinner_event
    finalist = dinner.ticket_types.get(name="Finalist")
    finalist.price_ugx = 150_000
    finalist.save()
    a = ContributionRoster.objects.create(
        event=dinner, full_name="Amani", reg_number="23/U/0001", expected_ugx=150_000
    )
    b = ContributionRoster.objects.create(
        event=dinner, full_name="Brenda", reg_number="23/U/0002", expected_ugx=150_000
    )
    ContributionRoster.objects.create(
        event=dinner, full_name="Collins", reg_number="23/U/0003", expected_ugx=150_000
    )
    # Online: Amani buys a Finalist ticket (confirmed), plus a pending one that must not count.
    paid = order_for(dinner, finalist, 1, regs=["23/U/0001"])
    record_offline_payment(actor=treasurer, order=paid, amount_ugx=150_000, method="momo")
    # Offline: Brenda pays part in cash against the class list.
    record_offline_payment(actor=treasurer, roster_entry=b, amount_ugx=100_000, method="cash")
    order_for(dinner, finalist, 1, regs=["23/U/0003"])  # pending: not counted
    summary = contributions.summary(dinner)
    assert (summary.online, summary.offline, summary.collected) == (150_000, 100_000, 250_000)
    assert summary.target == 28_000_000 and summary.percent == 0
    status = {r.entry.full_name: r.status for r in summary.rows}
    assert status == {"Amani": "paid", "Brenda": "partial", "Collins": "unpaid"}
    assert contributions_collected(career_week) == 250_000
    # Guest tickets never count, and order-linked offline money isn't counted twice.
    assert OfflinePayment.objects.filter(roster_entry=a).count() == 0
    client.force_login(treasurer)
    html = client.get(reverse("payments_manage:contributions", args=[dinner.slug])).content.decode()
    assert "UGX 250,000" in html and "Partly paid" in html
    assert (
        "UGX 250,000"
        in client.get(reverse("programme:series", args=[career_week.slug])).content.decode()
    )


def test_roster_csv_upload(client, career_week, treasurer):
    client.force_login(treasurer)
    url = reverse("payments_manage:contributions", args=[career_week.dinner_event.slug])
    csv = b'full_name,reg_number,email,expected_ugx\nAmani Kato,23/U/0001,a@example.com,"150,000"\nBrenda,23/U/0002,,\n'
    client.post(url, {"action": "upload", "file": SimpleUploadedFile("list.csv", csv, "text/csv")})
    rows = {r.reg_number: r.expected_ugx for r in ContributionRoster.objects.all()}
    assert rows == {"23/U/0001": 150_000, "23/U/0002": None}
    assert AuditLog.objects.filter(action="roster.uploaded").exists()
    bad = b"name,reg\nx,y\n"
    response = client.post(
        url, {"action": "upload", "file": SimpleUploadedFile("bad.csv", bad, "text/csv")}
    )
    assert "full_name and reg_number" in response.content.decode()


def donation_data(**extra):
    return {
        "amount": "50000",
        "email": "alum@example.com",
        "name": "Old Boy",
        "consent": "on",
        **extra,
    }


def test_donation_flow_manual_then_marked_received(client, career_week, treasurer):
    url = reverse("programme:donate", args=[career_week.slug])
    assert client.get(url).status_code == 200
    response = client.post(url, donation_data(message="Go CoCIS!"))
    donation = Donation.objects.get()
    assert (
        response.url == donation.get_absolute_url() and donation.status == Donation.Status.PENDING
    )
    assert "How to pay" in client.get(donation.get_absolute_url()).content.decode()
    assert "Old Boy" not in client.get(url).content.decode()  # not on the wall until paid
    client.force_login(treasurer)
    client.post(
        reverse("payments_manage:donation_received", args=[donation.reference]),
        {"amount_ugx": 50_000, "method": "momo"},
    )
    donation.refresh_from_db()
    assert donation.status == Donation.Status.PAID
    client.logout()
    assert "Old Boy" in client.get(url).content.decode()


def test_donation_minimum_custom_amount_and_anonymous(client, career_week):
    url = reverse("programme:donate", args=[career_week.slug])
    response = client.post(url, donation_data(amount="other", custom_amount=4_999))
    assert (
        "minimum donation is UGX 5,000" in response.content.decode()
        and not Donation.objects.exists()
    )
    client.post(url, donation_data(amount="other", custom_amount=7_500, is_anonymous="on"))
    donation = Donation.objects.get()
    assert donation.amount_ugx == 7_500 and donation.is_anonymous and donation.public_name == ""
    assert client.post(url, donation_data(amount="20000", consent="")).status_code == 200
    assert Donation.objects.count() == 1


def test_donations_not_offered_for_election_series(client):
    from events.models import EventSeries

    EventSeries.objects.create(
        name="Decides", slug="decides-2027", year=2027, kind=EventSeries.Kind.ELECTIONS
    )
    assert client.get(reverse("programme:donate", args=["decides-2027"])).status_code == 404
