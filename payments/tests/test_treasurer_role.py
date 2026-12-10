"""Treasurer role (docs/TREASURER_PLAN.md): permissions, offline payments for donations and
sponsorships, money rules, reversals, second approval, quiet hours, the daily summary and the
exports. Ticket money is the ticketing partner's (ticketing/tests)."""

from __future__ import annotations

import csv
import io
from datetime import date, datetime

import pytest
from django.urls import reverse
from freezegun import freeze_time

from conftest import make_user
from core.models import AuditLog, EmailOutbox, SiteSettings
from payments import finance
from payments.models import Donation, OfflinePayment
from payments.services import (
    PaymentRuleError,
    approve_offline_payment,
    record_offline_payment,
    reverse_offline_payment,
)
from programme.tests.conftest import EAT
from sponsors.models import Sponsor, Sponsorship, SponsorTier

pytestmark = pytest.mark.django_db
NOW = datetime(2027, 1, 5, 12, tzinfo=EAT)


@pytest.fixture(autouse=True)
def frozen():
    with freeze_time(NOW, tick=True) as f:
        yield f


@pytest.fixture
def donation(career_week):
    return Donation.objects.create(
        series=career_week,
        name="Grace Donor",
        email="grace@example.com",
        phone="0770000000",
        amount_ugx=120_000,
        provider="manual",
    )


@pytest.fixture
def sponsorship(career_week):
    tier = SponsorTier.objects.create(name="Silver", rank=3, min_amount_ugx=2_000_000)
    return Sponsorship.objects.create(
        sponsor=Sponsor.objects.create(name="Acme (sample)", slug="acme"),
        series=career_week,
        tier=tier,
        amount_ugx=2_000_000,
        status=Sponsorship.Status.PLEDGED,
    )


@pytest.fixture
def treasurer2(db):
    from accounts.roles import Role

    return make_user("treasurer2@example.com", Role.TREASURER)


def pay(target, amount, actor, **kw):
    field = "donation" if isinstance(target, Donation) else "sponsorship"
    p = record_offline_payment(
        actor=actor, amount_ugx=amount, method="cash", **{field: target}, **kw
    )
    target.refresh_from_db()
    return p


# --- Permission matrix ----------------------------------------------------------------------


def finance_urls(series):
    return [
        reverse("finance:dashboard", args=[series.slug]),
        reverse("finance:payments", args=[series.slug]),
        reverse("finance:record", args=[series.slug]),
        reverse("finance:sponsorships", args=[series.slug]),
        reverse("finance:export", args=[series.slug, "payments"]),
        reverse("finance:export", args=[series.slug, "donations"]),
        reverse("finance:export", args=[series.slug, "sponsorships"]),
        reverse("finance:approvals"),
    ]


def test_treasurer_can_open_every_finance_page(client, treasurer, career_week, donation):
    client.force_login(treasurer)
    for url in finance_urls(career_week):
        assert client.get(url).status_code == 200, url


def test_retired_ticket_exports_are_gone(client, treasurer, career_week):
    client.force_login(treasurer)
    for kind in ("instalments", "contributions"):
        url = reverse("finance:export", args=[career_week.slug, kind])
        assert client.get(url).status_code == 404, kind


def test_organiser_and_approver_are_refused_finance(client, organiser, approver, career_week):
    for user in (organiser, approver):
        client.force_login(user)
        for url in finance_urls(career_week):
            assert client.get(url).status_code == 403, (user.email, url)


def test_super_admin_only_gets_the_approval_queue(client, super_admin, career_week):
    client.force_login(super_admin)
    approvals = reverse("finance:approvals")
    for url in finance_urls(career_week):
        expected = 200 if url == approvals else 403
        assert client.get(url).status_code == expected, url


def test_treasurer_must_not_publish_change_roles_settings_or_results(client, treasurer, organiser):
    from events.models import Event
    from events.services import TransitionError, approve
    from events.tests.factories import make_event

    pending = make_event(organiser, status=Event.Status.PENDING)
    with pytest.raises(TransitionError):
        approve(pending, treasurer)
    client.force_login(treasurer)
    assert client.get(reverse("events_manage:approvals")).status_code == 403
    for url in (
        "/admin/",
        "/admin/accounts/user/",
        "/admin/core/sitesettings/",
        "/admin/elections/",
    ):
        r = client.get(url)
        assert r.status_code in (302, 403, 404), url
        if r.status_code == 302:
            assert "/login/" in r["Location"]


def test_nobody_can_delete_offline_payments_in_admin(client, super_admin, donation, treasurer):
    p = pay(donation, 20_000, treasurer)
    client.force_login(super_admin)
    r = client.post(f"/admin/payments/offlinepayment/{p.pk}/delete/", {"post": "yes"})
    assert r.status_code in (403, 302)
    assert OfflinePayment.objects.filter(pk=p.pk).exists()


# --- Offline payments count like online ones ------------------------------------------------


def test_offline_payment_completes_a_donation_with_a_receipt(donation, treasurer):
    pay(donation, 30_000, treasurer)
    assert donation.status == Donation.Status.PENDING
    pay(donation, 90_000, treasurer)
    assert donation.status == Donation.Status.PAID
    assert EmailOutbox.objects.filter(subject__startswith="Thank you for your donation").exists()


def test_every_payment_is_audited(donation, treasurer):
    p = pay(donation, 20_000, treasurer, reference="CASH-001")
    log = AuditLog.objects.get(action="offline_payment.recorded", object_id=str(p.pk))
    assert log.actor == treasurer and log.changes["reference"] == "CASH-001"


def test_a_payment_needs_exactly_one_target(treasurer, donation, sponsorship):
    from django.core.exceptions import ValidationError

    with pytest.raises(ValidationError):
        record_offline_payment(actor=treasurer, amount_ugx=1_000, method="cash")
    with pytest.raises(ValidationError):
        record_offline_payment(
            actor=treasurer,
            amount_ugx=1_000,
            method="cash",
            donation=donation,
            sponsorship=sponsorship,
        )


# --- Money rules ----------------------------------------------------------------------------


def test_overpayment_is_refused(donation, treasurer):
    with pytest.raises(PaymentRuleError, match="more than"):
        pay(donation, 120_001, treasurer)
    assert not OfflinePayment.objects.exists()


def test_future_date_is_refused(donation, treasurer):
    with pytest.raises(PaymentRuleError):
        pay(donation, 20_000, treasurer, received_on=date(2027, 1, 6))


def test_reversal_needs_a_reason_and_restores_the_balance(sponsorship, treasurer):
    p = pay(sponsorship, 50_000, treasurer)
    with pytest.raises(PaymentRuleError):
        reverse_offline_payment(p, treasurer, "  ")
    reversal = reverse_offline_payment(p, treasurer, "Typed 50,000 instead of 5,000")
    p.refresh_from_db()
    assert p.status == OfflinePayment.Status.REVERSED
    assert reversal.status == OfflinePayment.Status.REVERSAL and reversal.reverses == p
    assert finance.sponsorship_paid(sponsorship) == 0
    assert OfflinePayment.objects.count() == 2  # nothing deleted
    assert AuditLog.objects.filter(action="offline_payment.reversed").exists()
    with pytest.raises(PaymentRuleError):
        reverse_offline_payment(p, treasurer, "again")


def test_a_received_donation_is_not_reversed(donation, treasurer):
    p = pay(donation, 120_000, treasurer)
    with pytest.raises(PaymentRuleError, match="received"):
        reverse_offline_payment(p, treasurer, "mistake")


# --- Second approval ------------------------------------------------------------------------


def test_large_payment_waits_for_a_second_approver(sponsorship, treasurer, treasurer2):
    p = pay(sponsorship, 600_000, treasurer)
    assert p.status == OfflinePayment.Status.PENDING_APPROVAL
    assert finance.sponsorship_paid(sponsorship) == 0  # does not count yet
    assert EmailOutbox.objects.filter(subject__startswith="Second approval needed").exists()
    with pytest.raises(PaymentRuleError):
        approve_offline_payment(p, treasurer)  # not the recorder
    approve_offline_payment(p, treasurer2)
    assert finance.sponsorship_paid(sponsorship) == 600_000


def test_threshold_is_a_setting(donation, treasurer, super_admin):
    s = SiteSettings.load()
    s.second_approval_threshold_ugx = 10_000
    s.save()
    p = pay(donation, 20_000, treasurer)
    assert p.status == OfflinePayment.Status.PENDING_APPROVAL
    approve_offline_payment(p, super_admin)  # the Super-admin may approve too
    p.refresh_from_db()
    assert p.status == OfflinePayment.Status.COUNTED and p.approved_by == super_admin


# --- Quiet hours and the daily summary ------------------------------------------------------


@pytest.mark.parametrize(
    ("hour", "quiet"), [(6, True), (7, False), (12, False), (20, False), (21, True), (23, True)]
)
def test_quiet_hours_boundaries(hour, quiet):
    assert (
        finance.next_allowed_send(datetime(2027, 1, 5, hour, 30, tzinfo=EAT)) is not None
    ) is quiet


def test_daily_summary_once_a_day_after_seven(donation, treasurer, frozen):
    pay(donation, 20_000, treasurer)
    frozen.move_to(datetime(2027, 1, 6, 6, 0, tzinfo=EAT))
    assert finance.send_finance_digest() is False  # before 07:00
    frozen.move_to(datetime(2027, 1, 6, 7, 15, tzinfo=EAT))
    assert finance.send_finance_digest() is True
    assert finance.send_finance_digest() is False  # once a day
    msg = EmailOutbox.objects.get(subject__startswith="Money summary")
    assert "UGX 20,000" in msg.body_text and treasurer.email in msg.to


# --- Sponsorships ---------------------------------------------------------------------------


def test_sponsorship_payments_move_the_status(sponsorship, treasurer):
    record_offline_payment(
        actor=treasurer, sponsorship=sponsorship, amount_ugx=500_000, method="bank"
    )
    sponsorship.refresh_from_db()
    assert sponsorship.status == Sponsorship.Status.PLEDGED
    assert finance.sponsorship_paid(sponsorship) == 500_000
    second = record_offline_payment(
        actor=treasurer, sponsorship=sponsorship, amount_ugx=1_500_000, method="bank"
    )
    assert second.status == OfflinePayment.Status.PENDING_APPROVAL  # above 500,000
    with pytest.raises(PaymentRuleError, match="more than"):
        record_offline_payment(
            actor=treasurer, sponsorship=sponsorship, amount_ugx=1_600_000, method="bank"
        )


# --- Exports match the dashboard -----------------------------------------------------------


def _csv(response):
    return list(csv.DictReader(io.StringIO(response.content.decode())))


def test_csv_exports_match_dashboard_totals(client, donation, sponsorship, treasurer, career_week):
    pay(donation, 30_000, treasurer)
    pay(sponsorship, 200_000, treasurer)
    p = pay(donation, 20_000, treasurer)
    reverse_offline_payment(p, treasurer, "duplicate entry")
    client.force_login(treasurer)
    dash = finance.dashboard(career_week)
    assert dash["collected"] == 230_000
    rows = _csv(client.get(reverse("finance:export", args=[career_week.slug, "payments"])))
    assert sum(int(r["Amount (UGX)"]) for r in rows if r["Counts"] == "yes") == dash["collected"]
    assert "UGX" not in rows[0]["Amount (UGX)"] and "," not in rows[0]["Amount (UGX)"]
    sp = _csv(client.get(reverse("finance:export", args=[career_week.slug, "sponsorships"])))
    assert int(sp[0]["Paid (UGX)"]) == dash["sp_paid"] == 200_000


def test_payments_list_filters_and_search(client, donation, treasurer, career_week):
    pay(donation, 20_000, treasurer, reference="MOMO-77")
    client.force_login(treasurer)
    url = reverse("finance:payments", args=[career_week.slug])
    assert "MOMO-77" in client.get(url + "?q=grace").content.decode()
    assert "MOMO-77" not in client.get(url + "?q=nobody").content.decode()
    assert "MOMO-77" not in client.get(url + "?method=bank").content.decode()
    assert "MOMO-77" in client.get(url + "?status=counted&from=2027-01-01").content.decode()


def test_record_form_records_and_refuses_overpayment(client, donation, treasurer, career_week):
    client.force_login(treasurer)
    url = reverse("finance:record", args=[career_week.slug])
    data = {
        "paid_for": "donation",
        "donation_ref": donation.reference,
        "amount_ugx": "999999",
        "method": "cash",
        "received_on": "2027-01-05",
    }
    r = client.post(url, data)
    assert r.status_code == 200 and "more than" in r.content.decode()
    data["amount_ugx"] = "20000"
    assert client.post(url, data).status_code == 302
    assert donation.offline_payments.counted().total() == 20_000


def test_dashboard_shows_partner_ticket_sales(client, treasurer, career_week):
    from ticketing.models import PartnerSale, TicketingLink

    link = TicketingLink.objects.create(
        event=career_week.dinner_event, partner_event_ref="EVT-1", link_url="https://t.test/e"
    )
    PartnerSale.objects.create(
        link=link,
        external_id="S-1",
        status=PartnerSale.Status.PARTIAL,
        ticket_type="Single",
        total_ugx=120_000,
        paid_ugx=50_000,
        partner_updated_at=NOW,
    )
    dash = finance.dashboard(career_week)
    assert dash["tickets_received"] == 50_000 and dash["tickets_owed"] == 70_000
    assert dash["collected"] == 0  # partner money is never mixed into ours
    client.force_login(treasurer)
    html = client.get(reverse("finance:dashboard", args=[career_week.slug])).content.decode()
    assert "UGX 50,000" in html
