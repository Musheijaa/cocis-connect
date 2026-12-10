"""Treasurer role (docs/TREASURER_PLAN.md): permissions, offline payments counting like online
ones, money rules, reversals, second approval, bulk reminders and quiet hours, exports."""

from __future__ import annotations

import csv
import io
from datetime import datetime

import pytest
from django.urls import reverse
from freezegun import freeze_time

from conftest import make_user
from core.models import AuditLog, EmailOutbox, SiteSettings
from payments import finance
from payments.models import OfflinePayment
from payments.services import (
    PaymentRuleError,
    approve_offline_payment,
    record_offline_payment,
    reverse_offline_payment,
)
from programme.tests.conftest import EAT
from sponsors.models import Sponsor, Sponsorship, SponsorTier
from tickets import installments
from tickets.contributions import collected
from tickets.models import Order, ReminderLog
from tickets.services import LineRequest, create_order
from tickets.tests.factories import BUYER, make_ticket_type

pytestmark = pytest.mark.django_db
NOW = datetime(2027, 1, 5, 12, tzinfo=EAT)


@pytest.fixture(autouse=True)
def frozen():
    with freeze_time(NOW, tick=True) as f:
        yield f


@pytest.fixture
def single(career_week):
    return make_ticket_type(
        career_week.dinner_event,
        name="Single",
        price_ugx=120_000,
        installment_deposit_ugx=20_000,
        min_installment_ugx=20_000,
        counts_toward_contribution=True,
        requires_reg_number=False,
        balance_due_at=datetime(2027, 3, 13, 23, 59, tzinfo=EAT),
    )


@pytest.fixture
def order(career_week, single):
    return create_order(
        career_week.dinner_event,
        BUYER,
        [LineRequest(single.pk, "Amina", "", "")],
        provider_name="manual",
        provider_is_online=False,
        installments=True,
    )


@pytest.fixture
def treasurer2(db):
    from accounts.roles import Role

    return make_user("treasurer2@example.com", Role.TREASURER)


def pay(order, amount, actor, **kw):
    p = record_offline_payment(actor=actor, order=order, amount_ugx=amount, method="cash", **kw)
    order.refresh_from_db()
    return p


# --- Permission matrix ----------------------------------------------------------------------


def finance_urls(series, order):
    return [
        reverse("finance:dashboard", args=[series.slug]),
        reverse("finance:payments", args=[series.slug]),
        reverse("finance:record", args=[series.slug]),
        reverse("finance:instalments", args=[series.slug]),
        reverse("finance:sponsorships", args=[series.slug]),
        reverse("finance:export", args=[series.slug, "payments"]),
        reverse("finance:export", args=[series.slug, "instalments"]),
        reverse("finance:export", args=[series.slug, "donations"]),
        reverse("finance:export", args=[series.slug, "sponsorships"]),
        reverse("finance:export", args=[series.slug, "contributions"]),
        reverse("finance:approvals"),
        reverse("tickets_manage:door_lookup", args=[series.dinner_event.slug]) + "?q=Grace",
    ]


def test_treasurer_can_open_every_finance_page(client, treasurer, career_week, order):
    client.force_login(treasurer)
    for url in finance_urls(career_week, order):
        assert client.get(url).status_code == 200, url


def test_organiser_and_approver_are_refused_finance(
    client, organiser, approver, career_week, order
):
    for user in (organiser, approver):
        client.force_login(user)
        for url in finance_urls(career_week, order):
            assert client.get(url).status_code == 403, (user.email, url)


def test_super_admin_only_gets_the_approval_queue(client, super_admin, career_week, order):
    client.force_login(super_admin)
    urls = finance_urls(career_week, order)
    approvals = reverse("finance:approvals")
    for url in urls:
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


def test_nobody_can_delete_offline_payments_in_admin(client, super_admin, order, treasurer):
    p = pay(order, 20_000, treasurer)
    client.force_login(super_admin)
    r = client.post(f"/admin/payments/offlinepayment/{p.pk}/delete/", {"post": "yes"})
    assert r.status_code in (403, 302)
    assert OfflinePayment.objects.filter(pk=p.pk).exists()


# --- An offline payment counts like an online one ---------------------------------------------


def test_offline_payment_updates_balance_reveal_contribution_and_receipt(order, treasurer):
    dinner = order.event
    before = collected(dinner)
    pay(order, 30_000, treasurer)
    assert order.balance_ugx == 90_000
    assert [b.key for b in installments.reveal(order).bands if b.unlocked] == ["header", "names"]
    assert collected(dinner) == before + 30_000  # counts as soon as it is paid
    assert EmailOutbox.objects.filter(subject__startswith="Payment received").exists()
    assert not order.tickets.exists()  # no QR before 100%
    pay(order, 90_000, treasurer)
    assert order.status == Order.Status.PAID
    assert order.tickets.count() == 1  # full ticket + QR at 100%


def test_every_payment_is_audited(order, treasurer):
    p = pay(order, 20_000, treasurer, reference="CASH-001")
    log = AuditLog.objects.get(action="offline_payment.recorded", object_id=str(p.pk))
    assert log.actor == treasurer and log.changes["reference"] == "CASH-001"


# --- Money rules ----------------------------------------------------------------------------


def test_minimum_installment_unless_it_clears_the_balance(order, treasurer):
    with pytest.raises(PaymentRuleError, match="smallest part-payment"):
        pay(order, 5_000, treasurer)
    pay(order, 110_000, treasurer)  # leaves 10,000: below the minimum...
    pay(order, 10_000, treasurer)  # ...but it clears the balance, so it is allowed
    assert order.status == Order.Status.PAID


def test_overpayment_is_refused(order, treasurer):
    with pytest.raises(PaymentRuleError, match="more than"):
        pay(order, 120_001, treasurer)
    assert not OfflinePayment.objects.exists()


def test_future_date_is_refused(order, treasurer):
    from datetime import date

    with pytest.raises(PaymentRuleError):
        pay(order, 20_000, treasurer, received_on=date(2027, 1, 6))


def test_reversal_needs_a_reason_and_restores_the_balance(order, treasurer):
    p = pay(order, 50_000, treasurer)
    with pytest.raises(PaymentRuleError):
        reverse_offline_payment(p, treasurer, "  ")
    reversal = reverse_offline_payment(p, treasurer, "Typed 50,000 instead of 5,000")
    order.refresh_from_db()
    p.refresh_from_db()
    assert p.status == OfflinePayment.Status.REVERSED
    assert reversal.status == OfflinePayment.Status.REVERSAL and reversal.reverses == p
    assert order.balance_ugx == 120_000 and order.deposit_paid_at is None
    assert OfflinePayment.objects.count() == 2  # nothing deleted
    assert AuditLog.objects.filter(action="offline_payment.reversed").exists()
    with pytest.raises(PaymentRuleError):
        reverse_offline_payment(p, treasurer, "again")


def test_a_paid_order_is_refunded_not_reversed(order, treasurer):
    p = pay(order, 120_000, treasurer)
    with pytest.raises(PaymentRuleError, match="refund"):
        reverse_offline_payment(p, treasurer, "mistake")


# --- Second approval ------------------------------------------------------------------------


@pytest.fixture
def couple(career_week):
    return make_ticket_type(
        career_week.dinner_event,
        name="Table",
        price_ugx=900_000,
        installment_deposit_ugx=100_000,
        balance_due_at=datetime(2027, 3, 13, 23, 59, tzinfo=EAT),
    )


def test_large_payment_waits_for_a_second_approver(
    career_week, couple, treasurer, treasurer2, super_admin
):
    big = create_order(
        career_week.dinner_event,
        BUYER,
        [LineRequest(couple.pk, "Amina", "", "")],
        provider_name="manual",
        provider_is_online=False,
        installments=True,
    )
    p = pay(big, 600_000, treasurer)
    assert p.status == OfflinePayment.Status.PENDING_APPROVAL
    assert big.balance_ugx == 900_000  # does not count yet
    assert EmailOutbox.objects.filter(subject__startswith="Second approval needed").exists()
    with pytest.raises(PaymentRuleError):
        approve_offline_payment(p, treasurer)  # not the recorder
    approve_offline_payment(p, treasurer2)
    big.refresh_from_db()
    assert big.balance_ugx == 300_000
    # The Super-admin may approve too.
    p2 = pay(big, 300_000, treasurer2)
    assert p2.status == OfflinePayment.Status.COUNTED  # at or below the limit: counts at once
    big.refresh_from_db()
    assert big.status == Order.Status.PAID


def test_threshold_is_a_setting(order, treasurer, super_admin):
    s = SiteSettings.load()
    s.second_approval_threshold_ugx = 10_000
    s.save()
    p = pay(order, 20_000, treasurer)
    assert p.status == OfflinePayment.Status.PENDING_APPROVAL
    approve_offline_payment(p, super_admin)
    p.refresh_from_db()
    assert p.status == OfflinePayment.Status.COUNTED and p.approved_by == super_admin


# --- Bulk reminders and quiet hours ---------------------------------------------------------


def test_bulk_reminders_are_logged_once_a_day(order, treasurer):
    sent, skipped = finance.send_manual_reminders([order], treasurer)
    assert (sent, skipped) == (1, 0)
    assert ReminderLog.objects.filter(order=order, kind="manual", sent_by=treasurer).count() == 1
    assert finance.send_manual_reminders([order], treasurer) == (0, 1)  # no duplicate today


def test_reminders_wait_for_the_end_of_quiet_hours(order, treasurer, frozen):
    frozen.move_to(datetime(2027, 1, 5, 22, 30, tzinfo=EAT))
    finance.send_manual_reminders([order], treasurer)
    msg = EmailOutbox.objects.get(subject__startswith="Reminder:")
    assert msg.sent_at is None
    assert msg.next_attempt_at == datetime(2027, 1, 6, 7, 0, tzinfo=EAT)


@pytest.mark.parametrize(
    ("hour", "quiet"), [(6, True), (7, False), (12, False), (20, False), (21, True), (23, True)]
)
def test_quiet_hours_boundaries(hour, quiet):
    assert (
        finance.next_allowed_send(datetime(2027, 1, 5, hour, 30, tzinfo=EAT)) is not None
    ) is quiet


def test_overdue_notices_are_copied_to_treasurers(order, treasurer, frozen):
    pay(order, 20_000, treasurer)
    frozen.move_to(datetime(2027, 3, 15, 10, tzinfo=EAT))  # after the clear-by date
    installments.send_installment_reminders()
    copies = EmailOutbox.objects.filter(subject__startswith="Copy: balance overdue")
    assert copies.count() == 1 and treasurer.email in copies.get().to


def test_tracker_states(order, treasurer, career_week, frozen):
    rows = finance.tracker_rows(career_week)
    assert rows[0].state == "not_started"
    pay(order, 20_000, treasurer)
    assert finance.tracker_rows(career_week)[0].state == "partial"
    frozen.move_to(datetime(2027, 3, 15, 10, tzinfo=EAT))
    assert finance.tracker_rows(career_week)[0].state == "overdue"
    pay(order, 100_000, treasurer)
    assert finance.tracker_rows(career_week)[0].state == "cleared"


# --- Daily summary --------------------------------------------------------------------------


def test_daily_summary_once_a_day_after_seven(order, treasurer, frozen):
    pay(order, 20_000, treasurer)
    frozen.move_to(datetime(2027, 1, 6, 6, 0, tzinfo=EAT))
    assert finance.send_finance_digest() is False  # before 07:00
    frozen.move_to(datetime(2027, 1, 6, 7, 15, tzinfo=EAT))
    assert finance.send_finance_digest() is True
    assert finance.send_finance_digest() is False  # once a day
    msg = EmailOutbox.objects.get(subject__startswith="Money summary")
    assert "UGX 20,000" in msg.body_text and treasurer.email in msg.to


# --- Sponsorships ---------------------------------------------------------------------------


def test_sponsorship_payments_move_the_status(career_week, treasurer):
    tier = SponsorTier.objects.create(name="Silver", rank=3, min_amount_ugx=2_000_000)
    sp = Sponsorship.objects.create(
        sponsor=Sponsor.objects.create(name="Acme (sample)", slug="acme"),
        series=career_week,
        tier=tier,
        amount_ugx=2_000_000,
        status=Sponsorship.Status.PLEDGED,
    )
    record_offline_payment(actor=treasurer, sponsorship=sp, amount_ugx=500_000, method="bank")
    sp.refresh_from_db()
    assert sp.status == Sponsorship.Status.PLEDGED and finance.sponsorship_paid(sp) == 500_000
    second = record_offline_payment(
        actor=treasurer, sponsorship=sp, amount_ugx=1_500_000, method="bank"
    )
    assert second.status == OfflinePayment.Status.PENDING_APPROVAL  # above 500,000
    with pytest.raises(PaymentRuleError, match="more than"):
        record_offline_payment(actor=treasurer, sponsorship=sp, amount_ugx=1_600_000, method="bank")


# --- Exports match the dashboard -----------------------------------------------------------


def _csv(response):
    return list(csv.DictReader(io.StringIO(response.content.decode())))


def test_csv_exports_match_dashboard_totals(client, order, treasurer, career_week):
    pay(order, 30_000, treasurer)
    p = pay(order, 20_000, treasurer)
    reverse_offline_payment(p, treasurer, "duplicate entry")
    client.force_login(treasurer)
    dash = finance.dashboard(career_week)
    rows = _csv(client.get(reverse("finance:export", args=[career_week.slug, "payments"])))
    assert sum(int(r["Amount (UGX)"]) for r in rows if r["Counts"] == "yes") == dash["collected"]
    inst = _csv(client.get(reverse("finance:export", args=[career_week.slug, "instalments"])))
    assert sum(int(r["Balance (UGX)"]) for r in inst) == dash["outstanding"] == 90_000
    contrib = client.get(reverse("finance:export", args=[career_week.slug, "contributions"]))
    assert f"Collected (UGX),{dash['contrib'].collected}" in contrib.content.decode()
    assert "UGX" not in rows[0]["Amount (UGX)"] and "," not in rows[0]["Amount (UGX)"]


def test_payments_list_filters_and_search(client, order, treasurer, career_week):
    pay(order, 20_000, treasurer, reference="MOMO-77")
    client.force_login(treasurer)
    url = reverse("finance:payments", args=[career_week.slug])
    assert "MOMO-77" in client.get(url + "?q=grace").content.decode()
    assert "MOMO-77" not in client.get(url + "?q=nobody").content.decode()
    assert "MOMO-77" not in client.get(url + "?method=bank").content.decode()
    assert "MOMO-77" in client.get(url + "?status=counted&from=2027-01-01").content.decode()


# --- Record form and door payments ----------------------------------------------------------


def test_record_form_records_and_refuses_overpayment(client, order, treasurer, career_week):
    client.force_login(treasurer)
    url = reverse("finance:record", args=[career_week.slug])
    data = {
        "paid_for": "order",
        "order_ref": order.reference,
        "amount_ugx": "999999",
        "method": "cash",
        "received_on": "2027-01-05",
    }
    r = client.post(url, data)
    assert r.status_code == 200 and "more than" in r.content.decode()
    data["amount_ugx"] = "20000"
    assert client.post(url, data).status_code == 302
    order.refresh_from_db()
    assert order.balance_ugx == 100_000


def test_door_payment_then_check_in(client, order, treasurer, career_week):
    pay(order, 100_000, treasurer)
    client.force_login(treasurer)
    slug = career_week.dinner_event.slug
    found = client.get(
        reverse("tickets_manage:door_lookup", args=[slug]) + "?q=0770000000", HTTP_HX_REQUEST="true"
    )
    assert "Owes" in found.content.decode() and "20,000" in found.content.decode()
    paid = client.post(
        reverse("tickets_manage:door_pay", args=[slug, order.reference]),
        {"amount_ugx": "20000", "method": "cash"},
        HTTP_HX_REQUEST="true",
    )
    assert "Paid in full" in paid.content.decode()
    ticket = order.tickets.get()
    client.post(reverse("tickets_manage:checkin", args=[slug]), {"code": ticket.code})
    ticket.refresh_from_db()
    assert ticket.checked_in_at is not None


def test_organiser_checks_in_but_cannot_take_door_payments(client, organiser, order, career_week):
    client.force_login(organiser)
    slug = career_week.dinner_event.slug
    assert client.get(reverse("tickets_manage:checkin", args=[slug])).status_code == 200
    assert (
        "Pay at the door"
        not in client.get(reverse("tickets_manage:checkin", args=[slug])).content.decode()
    )
    r = client.post(
        reverse("tickets_manage:door_pay", args=[slug, order.reference]),
        {"amount_ugx": "20000", "method": "cash"},
    )
    assert r.status_code == 403
