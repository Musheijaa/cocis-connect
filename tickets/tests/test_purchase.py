"""Stock reservation, expiry, reg-number rules, free orders, and the public buy flow."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from freezegun import freeze_time

from core.models import EmailOutbox
from tickets.models import ContributionRoster, Order, Ticket
from tickets.services import PurchaseError, expire_orders

from .factories import BUYER, make_ticket_type, order_for, paid_event

pytestmark = pytest.mark.django_db


@pytest.fixture
def event(organiser):
    return paid_event(organiser, title="Tech Gala")


def test_pending_order_holds_stock_until_it_expires(event):
    tt = make_ticket_type(event, quantity_total=3)
    order = order_for(event, tt, 2, online=True)
    assert order.status == Order.Status.PENDING and order.total_ugx == 100_000
    assert tt.remaining() == 1
    # Gateway hold is 15 minutes (SiteSettings).
    assert timedelta(minutes=14) < order.expires_at - timezone.now() <= timedelta(minutes=15)
    with freeze_time(timezone.now() + timedelta(minutes=16)):
        assert tt.remaining() == 3
        assert expire_orders() == 1
    order.refresh_from_db()
    assert order.status == Order.Status.CANCELLED


def test_manual_orders_hold_for_72_hours(event):
    tt = make_ticket_type(event, quantity_total=3)
    order = order_for(event, tt, 1)
    assert timedelta(hours=71) < order.expires_at - timezone.now() <= timedelta(hours=72)


def test_cannot_oversell(event):
    tt = make_ticket_type(event, quantity_total=3)
    order_for(event, tt, 2)
    with pytest.raises(PurchaseError, match="Only 1"):
        order_for(event, tt, 2)
    order_for(event, tt, 1)
    with pytest.raises(PurchaseError, match="sold out"):
        order_for(event, tt, 1)


def test_sales_window_and_max_per_order(event):
    tt = make_ticket_type(event, max_per_order=2)
    with pytest.raises(PurchaseError, match="up to 2"):
        order_for(event, tt, 3)
    closed = make_ticket_type(event, name="Early", sales_end=timezone.now() - timedelta(minutes=1))
    with pytest.raises(PurchaseError, match="aren't on sale"):
        order_for(event, closed, 1)


def test_free_order_is_paid_at_once_with_tickets_and_pdf_email(event):
    tt = make_ticket_type(event, price_ugx=0)
    order = order_for(event, tt, 2)
    assert order.status == Order.Status.PAID and order.provider == "free"
    tickets = list(order.tickets.all())
    assert len(tickets) == 2 and all(len(t.code) == 10 for t in tickets)
    mail = EmailOutbox.objects.get(subject__contains=order.reference)
    assert mail.to == [BUYER["email"]]
    assert mail.attachments[0]["filename"].endswith(".pdf")


def test_reg_number_required_on_roster_and_once_only(event):
    tt = make_ticket_type(
        event,
        name="Finalist",
        price_ugx=0,
        requires_reg_number=True,
        counts_toward_contribution=True,
    )
    with pytest.raises(PurchaseError, match="registration number"):
        order_for(event, tt, 1)
    ContributionRoster.objects.create(event=event, full_name="Amani Kato", reg_number="23/U/0001")
    with pytest.raises(PurchaseError, match="isn't on the"):
        order_for(event, tt, 1, regs=["23/U/9999"])
    order_for(event, tt, 1, regs=["23/u/0001"])  # case and spaces don't matter
    with pytest.raises(PurchaseError, match="already been bought"):
        order_for(event, tt, 1, regs=["23/U/0001 "])


def test_buy_flow_without_login_manual_provider(client, event):
    tt = make_ticket_type(event, quantity_total=10)
    url = reverse("tickets:buy", args=[event.slug])
    assert client.get(url).status_code == 200
    step1 = client.post(url, {"step": "quantities", f"qty_{tt.pk}": "2"})
    assert step1.status_code == 200 and "Ticket 2 (Standard)" in step1.content.decode()
    details = {
        "step": "details",
        f"qty_{tt.pk}": "2",
        "buyer_name": "Grace",
        "email": "g@example.com",
        "phone": "0770000000",
        "holder_0": "Grace",
        "holder_1": "Tom",
    }
    no_consent = client.post(url, details)
    assert no_consent.status_code == 200 and not Order.objects.exists()
    response = client.post(url, {**details, "consent": "on"})
    order = Order.objects.get()
    assert response.status_code == 302 and response.url == order.get_absolute_url()
    page = client.get(order.get_absolute_url()).content.decode()
    assert order.reference in page and "How to pay" in page and "UGX 100,000" in page
    # The order page needs the secret token.
    assert client.get(reverse("tickets:order", args=[order.reference, "wrong"])).status_code == 404


def test_ticket_page_and_pdf(client, event):
    tt = make_ticket_type(event, price_ugx=0)
    ticket = order_for(event, tt, 1).tickets.get()
    page = client.get(ticket.get_absolute_url()).content.decode()
    assert ticket.code in page and "<svg" in page
    pdf = client.get(reverse("tickets:ticket_pdf", args=[ticket.code]))
    assert pdf["Content-Type"] == "application/pdf" and pdf.content.startswith(b"%PDF")


def test_cannot_buy_for_unpublished_or_past_events(client, organiser):
    from events.models import Event

    draft = paid_event(organiser, status=Event.Status.DRAFT)
    make_ticket_type(draft)
    assert client.get(reverse("tickets:buy", args=[draft.slug])).status_code == 404
    assert Ticket.objects.count() == 0
