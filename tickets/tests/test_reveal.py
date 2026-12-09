"""Installment ticket reveal, "I've paid" notices and installment reminders (Dec 2026)."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from django.urls import reverse
from freezegun import freeze_time

from core.models import EmailOutbox
from payments.services import record_offline_payment
from programme.tests.conftest import EAT
from tickets import installments
from tickets.models import InstallmentReminder, Order, PaymentNotice
from tickets.services import LineRequest, create_order
from tickets.tests.factories import BUYER, make_ticket_type, paid_event

pytestmark = pytest.mark.django_db
NOW = datetime(2027, 1, 5, 12, tzinfo=EAT)


@pytest.fixture(autouse=True)
def frozen():
    with freeze_time(NOW, tick=True) as f:
        yield f


@pytest.fixture
def order(organiser):
    event = paid_event(organiser, title="Dinner", starts_at=datetime(2027, 3, 20, 15, tzinfo=EAT))
    single = make_ticket_type(
        event,
        name="Single",
        price_ugx=120_000,
        installment_deposit_ugx=20_000,
        balance_due_at=datetime(2027, 3, 13, 23, 59, tzinfo=EAT),
    )
    return create_order(
        event,
        BUYER,
        [LineRequest(single.pk, "Amina", "", "")],
        provider_name="manual",
        provider_is_online=False,
        installments=True,
    )


def pay(order, amount, treasurer):
    record_offline_payment(actor=treasurer, order=order, amount_ugx=amount, method="momo")
    order.refresh_from_db()


def unlocked(order):
    return [b.key for b in installments.reveal(order).bands if b.unlocked]


def test_the_ticket_is_revealed_band_by_band(order, treasurer):
    assert unlocked(order) == []
    assert installments.reveal(order).band("header").needed_ugx == 20_000
    pay(order, 20_000, treasurer)  # deposit: 16%
    assert unlocked(order) == ["header"]
    assert installments.reveal(order).band("names").needed_ugx == 10_000  # 25% = 30,000
    pay(order, 10_000, treasurer)
    assert unlocked(order) == ["header", "names"]
    pay(order, 30_000, treasurer)  # 50%
    assert unlocked(order) == ["header", "names", "details"]
    pay(order, 30_000, treasurer)  # 75%
    r = installments.reveal(order)
    assert r.band("qr").unlocked and not r.complete and r.percent == 75
    pay(order, 30_000, treasurer)
    assert order.status == Order.Status.PAID and installments.reveal(order).complete


def test_no_qr_code_or_download_before_full_payment(client, order, treasurer):
    pay(order, 100_000, treasurer)
    html = client.get(order.get_absolute_url()).content.decode()
    assert "83% revealed" in html and "more unlocks your QR code" in html
    assert "Download ticket" not in html and not order.tickets.exists()
    pay(order, 20_000, treasurer)
    html = client.get(order.get_absolute_url()).content.decode()
    ticket = order.tickets.get()
    assert "Fully paid" in html and ticket.code in html
    assert reverse("tickets:ticket_pdf", args=[ticket.code]) in html


def test_locked_bands_hide_the_details(client, order):
    html = client.get(order.get_absolute_url()).content.decode()
    assert "Pay the deposit (UGX 20,000) to start revealing" in html
    assert (
        "0% revealed" in html and "Amina" not in html.split('id="reveal"')[1].split("</article>")[0]
    )


def test_buyer_reports_a_payment_and_the_treasurer_confirms_it(client, order, treasurer):
    url = order.get_absolute_url()
    data = {"amount": "20000", "method": "momo", "transaction_ref": "MP123", "consent": "on"}
    assert client.post(url, data).status_code == 302
    notice = PaymentNotice.objects.get()
    assert notice.status == "pending" and order.amount_received_ugx == 0
    assert EmailOutbox.objects.filter(subject__startswith="Payment to confirm").exists()
    # The same transaction can't be reported twice.
    assert "already reported" in client.post(url, data).content.decode()

    client.force_login(treasurer)
    confirm = reverse("payments_manage:notice_confirm", args=[notice.pk])
    client.post(confirm, {"amount_ugx": "20000"})
    client.post(confirm, {"amount_ugx": "20000"})  # idempotent
    order.refresh_from_db()
    assert order.amount_received_ugx == 20_000 and order.deposit_paid_at
    notice.refresh_from_db()
    assert notice.status == "confirmed" and notice.offline_payment.note.endswith(
        "(reported by buyer)"
    )


def test_reports_cannot_exceed_the_balance(client, order):
    data = {"amount": "other", "custom_amount": "130000", "method": "momo"}
    html = client.post(
        order.get_absolute_url(), {**data, "transaction_ref": "X1", "consent": "on"}
    ).content.decode()
    assert "more than is left to pay" in html and not PaymentNotice.objects.exists()


def test_only_the_treasurer_confirms_and_rejection_emails_the_buyer(
    client, order, organiser, treasurer
):
    notice = installments.report_payment(
        order, amount_ugx=20_000, method="momo", transaction_ref="BAD1"
    )
    client.force_login(organiser)
    r = client.post(reverse("payments_manage:notice_confirm", args=[notice.pk]))
    assert r.status_code == 403 and order.amount_received_ugx == 0
    client.force_login(treasurer)
    client.post(
        reverse("payments_manage:notice_reject", args=[notice.pk]), {"reason": "No such ID"}
    )
    notice.refresh_from_db()
    assert notice.status == "rejected"
    mail = EmailOutbox.objects.get(subject__startswith="We couldn't find your payment")
    assert "No such ID" in mail.body_text and mail.to == [order.email]


def test_suggested_amounts(order, treasurer):
    assert installments.suggested_amounts(order)[0] == (20_000, "the deposit: holds your place")
    pay(order, 20_000, treasurer)
    amounts = [a for a, _ in installments.suggested_amounts(order)]
    assert amounts == [10_000, 100_000]  # next reveal (25%), and everything left


def test_deposit_reminder_once_in_the_last_day_of_the_hold(order, frozen):
    assert installments.send_installment_reminders() == 0
    frozen.move_to(order.expires_at - timedelta(hours=5))
    assert installments.send_installment_reminders() == 1
    assert installments.send_installment_reminders() == 0
    assert "Hold your place" in EmailOutbox.objects.last().subject


def test_balance_reminders_count_down_and_never_repeat(order, treasurer, frozen):
    pay(order, 20_000, treasurer)
    due = order.balance_due_at
    sent = []
    for moment in [
        order.created_at + timedelta(days=31),
        due - timedelta(days=10),
        due - timedelta(days=6),
        due - timedelta(days=5),  # still the 7-day window: nothing new
        due - timedelta(hours=20),
        due + timedelta(hours=2),
        due + timedelta(days=2),
    ]:
        frozen.move_to(moment)
        installments.send_installment_reminders()
        sent = list(InstallmentReminder.objects.order_by("pk").values_list("kind", flat=True))
    assert sent == ["nudge-1", "due-14d", "due-7d", "due-1d", "overdue"]
    body = EmailOutbox.objects.filter(subject__startswith="Reminder").first().body_text
    assert "16% revealed" in body and order.get_absolute_url() in body


def test_no_reminders_once_paid_or_fully_reported(order, treasurer, frozen):
    pay(order, 20_000, treasurer)
    installments.report_payment(order, amount_ugx=100_000, method="bank", transaction_ref="B9")
    frozen.move_to(order.balance_due_at - timedelta(days=2))
    assert installments.send_installment_reminders() == 0
    pay(order, 100_000, treasurer)
    assert installments.send_installment_reminders() == 0


def test_send_reminders_command_includes_installments(order, frozen):
    from django.core.management import call_command

    frozen.move_to(order.expires_at - timedelta(hours=1))
    call_command("send_reminders")
    assert InstallmentReminder.objects.filter(kind="deposit").exists()


def test_wrong_token_cannot_report(client, order):
    url = reverse("tickets:order", args=[order.reference, "wrong"])
    assert client.post(url, {"amount": "20000"}).status_code == 404
