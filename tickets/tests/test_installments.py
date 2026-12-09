"""Dinner poster (Dec 2026): Single / Couple / Alumni tickets, couples on one ticket, and
installments recorded by the Treasurer."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from django.urls import reverse
from freezegun import freeze_time

from core.models import AuditLog
from payments.services import record_offline_payment
from programme.tests.conftest import EAT
from tickets import contributions
from tickets.models import Order
from tickets.services import (
    LineRequest,
    PurchaseError,
    create_order,
    expire_orders,
    refund_order,
)
from tickets.tests.factories import BUYER, make_ticket_type, paid_event

pytestmark = pytest.mark.django_db
NOW = datetime(2027, 2, 1, 12, tzinfo=EAT)


@pytest.fixture(autouse=True)
def frozen():
    with freeze_time(NOW, tick=True) as f:
        yield f


@pytest.fixture
def dinner(organiser):
    event = paid_event(organiser, title="Dinner", contribution_target_ugx=28_000_000)
    due = event.starts_at - timedelta(days=7)
    single = make_ticket_type(
        event,
        name="Single",
        price_ugx=120_000,
        installment_deposit_ugx=20_000,
        balance_due_at=due,
        counts_toward_contribution=True,
        quantity_total=1,
    )
    couple = make_ticket_type(
        event,
        name="Couple",
        price_ugx=200_000,
        admits=2,
        installment_deposit_ugx=50_000,
        balance_due_at=due,
        counts_toward_contribution=True,
    )
    return event, single, couple


def installment_order(event, tt, holder="Amina", guest=""):
    return create_order(
        event,
        BUYER,
        [LineRequest(tt.pk, holder, "", guest)],
        provider_name="flutterwave",
        provider_is_online=True,
        installments=True,
    )


def test_couple_ticket_needs_both_names_and_issues_one_ticket(dinner, treasurer):
    event, _, couple = dinner
    with pytest.raises(PurchaseError, match="both names"):
        installment_order(event, couple)
    order = create_order(
        event,
        BUYER,
        [LineRequest(couple.pk, "Amina", "", "Brian")],
        provider_name="manual",
        provider_is_online=False,
    )
    record_offline_payment(actor=treasurer, order=order, amount_ugx=200_000, method="momo")
    ticket = order.tickets.get()
    assert ticket.people == "Amina & Brian" and order.tickets.count() == 1


def test_installments_use_manual_payment_and_record_the_plan(dinner):
    event, single, _ = dinner
    order = installment_order(event, single)
    assert order.provider == "manual" and order.pay_in_installments
    assert order.deposit_ugx == 20_000 and order.balance_due_at == single.balance_due_at
    hold = order.expires_at - NOW  # manual hold until the deposit (72 h, clock ticks)
    assert timedelta(hours=72) <= hold < timedelta(hours=72, seconds=5)


def test_types_without_a_deposit_cannot_be_paid_in_installments(dinner):
    event, *_ = dinner
    full_only = make_ticket_type(event, name="Full only", price_ugx=100_000)
    with pytest.raises(PurchaseError, match="installments"):
        installment_order(event, full_only)


def test_deposit_holds_the_seat_past_the_hold_and_full_payment_issues_tickets(
    dinner, treasurer, frozen
):
    event, single, _ = dinner  # one Single left
    order = installment_order(event, single)
    record_offline_payment(actor=treasurer, order=order, amount_ugx=10_000, method="cash")
    order.refresh_from_db()
    assert order.deposit_paid_at is None and order.status == Order.Status.PENDING
    record_offline_payment(actor=treasurer, order=order, amount_ugx=10_000, method="momo")
    order.refresh_from_db()
    assert order.deposit_paid_at and AuditLog.objects.filter(action="order.deposit_received")
    from core.models import EmailOutbox

    assert "Still to pay: UGX 100,000" in EmailOutbox.objects.latest("pk").body_text

    frozen.tick(timedelta(days=4))  # past the 72-hour hold, sales still open
    assert expire_orders() == 0
    order.refresh_from_db()
    assert order.status == Order.Status.PENDING and not order.is_expired
    assert single.remaining() == 0  # the seat is still held
    with pytest.raises(PurchaseError, match="sold out"):
        installment_order(event, single, holder="Someone else")

    record_offline_payment(actor=treasurer, order=order, amount_ugx=100_000, method="bank")
    order.refresh_from_db()
    assert order.status == Order.Status.PAID and order.tickets.count() == 1


def test_installment_payments_count_toward_contributions_once(dinner, treasurer):
    event, single, couple = dinner
    order = installment_order(event, couple, guest="Brian")
    record_offline_payment(actor=treasurer, order=order, amount_ugx=50_000, method="momo")
    assert contributions.collected(event) == 50_000
    assert contributions.summary(event).installments == 50_000
    record_offline_payment(actor=treasurer, order=order, amount_ugx=150_000, method="momo")
    assert contributions.collected(event) == 200_000  # now counted through the paid ticket


def test_expired_order_with_no_money_is_still_cancelled(dinner, frozen):
    event, single, _ = dinner
    order = installment_order(event, single)
    frozen.tick(timedelta(hours=73))
    assert expire_orders() == 1
    order.refresh_from_db()
    assert order.status == Order.Status.CANCELLED


def test_treasurer_can_release_an_overdue_part_paid_seat(dinner, treasurer, frozen):
    event, single, _ = dinner
    order = installment_order(event, single)
    record_offline_payment(actor=treasurer, order=order, amount_ugx=20_000, method="cash")
    frozen.tick(timedelta(days=30))
    order.refresh_from_db()
    assert order.balance_overdue()
    refund_order(order, treasurer, "Deposit returned in cash")
    order.refresh_from_db()
    assert order.status == Order.Status.REFUNDED and single.remaining() == 1
    assert contributions.collected(event) == 0


def test_buy_page_shows_prices_and_installment_choice(client, dinner):
    event, single, couple = dinner
    page = client.get(reverse("tickets:buy", args=[event.slug])).content.decode()
    assert "120,000" in page and "200,000" in page and "Admits 2" in page
    assert "UGX 20,000 holds your place" in page
    step2 = client.post(
        reverse("tickets:buy", args=[event.slug]),
        {"step": "quantities", f"qty_{single.pk}": "0", f"qty_{couple.pk}": "1"},
    ).content.decode()
    assert "second person" in step2 and "Pay in installments: UGX 50,000 deposit" in step2
    done = client.post(
        reverse("tickets:buy", args=[event.slug]),
        {
            "step": "details",
            f"qty_{single.pk}": "0",
            f"qty_{couple.pk}": "1",
            "buyer_name": "Amina",
            "email": "amina@example.com",
            "phone": "0700000000",
            "holder_0": "Amina",
            "guest_0": "Brian",
            "payment_plan": "installments",
            "consent": "on",
        },
    )
    order = Order.objects.get()
    assert done.status_code == 302 and order.pay_in_installments and order.provider == "manual"
    page = client.get(order.get_absolute_url()).content.decode()
    assert "Paying in installments" in page and "Amina &amp; Brian" in page


def test_ticket_type_form_checks_installment_settings(client, organiser, treasurer):
    from tickets.forms import TicketTypeForm

    event = paid_event(organiser)
    base = {
        "name": "Single",
        "price_ugx": 120_000,
        "sales_start": NOW - timedelta(days=1),
        "sales_end": event.starts_at,
        "max_per_order": 4,
        "admits": 1,
    }
    assert not TicketTypeForm({**base, "installment_deposit_ugx": 120_000}, event=event).is_valid()
    assert not TicketTypeForm({**base, "installment_deposit_ugx": 20_000}, event=event).is_valid()
    late = event.starts_at + timedelta(hours=1)
    assert not TicketTypeForm(
        {**base, "installment_deposit_ugx": 20_000, "balance_due_at": late}, event=event
    ).is_valid()
    ok = event.starts_at - timedelta(days=3)
    assert TicketTypeForm(
        {**base, "installment_deposit_ugx": 20_000, "balance_due_at": ok}, event=event
    ).is_valid()
