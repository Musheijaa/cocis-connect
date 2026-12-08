from __future__ import annotations

import pytest
from django.urls import reverse

from tickets.services import check_in, refund_order

from .factories import make_ticket_type, order_for, paid_event

pytestmark = pytest.mark.django_db


@pytest.fixture
def setup(organiser):
    event = paid_event(organiser, title="Gala")
    other = paid_event(organiser, title="Other night")
    ticket = order_for(event, make_ticket_type(event, price_ugx=0), 1).tickets.get()
    other_ticket = order_for(other, make_ticket_type(other, price_ugx=0), 1).tickets.get()
    return event, ticket, other_ticket


def test_valid_then_duplicate(setup, organiser):
    event, ticket, _ = setup
    first = check_in(event, ticket.code, organiser)
    assert first.state == "valid" and first.ticket == ticket
    second = check_in(event, ticket.code.lower(), organiser)
    assert second.state == "duplicate" and "Already checked in at" in second.message


def test_qr_url_is_accepted(setup, organiser):
    event, ticket, _ = setup
    assert (
        check_in(event, "http://localhost:8000" + ticket.get_absolute_url(), organiser).state
        == "valid"
    )


def test_wrong_event_unknown_and_refunded(setup, organiser, treasurer):
    event, ticket, other_ticket = setup
    wrong = check_in(event, other_ticket.code, organiser)
    assert wrong.state == "invalid" and "Other night" in wrong.message
    assert check_in(event, "ZZZZZZZZZZ", organiser).state == "invalid"
    assert check_in(event, "hello", organiser).state == "invalid"
    refund_order(ticket.order, treasurer, "returned cash")
    assert check_in(event, ticket.code, organiser).state == "invalid"


def test_checkin_page_permissions_and_htmx(
    client, setup, organiser, other_organiser, treasurer, student
):
    event, ticket, _ = setup
    url = reverse("tickets_manage:checkin", args=[event.slug])
    for user, expected in ((student, 403), (other_organiser, 403), (treasurer, 200)):
        client.force_login(user)
        assert client.get(url).status_code == expected
    client.force_login(organiser)
    page = client.get(url).content.decode()
    assert "0 of 1 in" in page and "html5-qrcode" in page
    response = client.post(url, {"code": ticket.code}, HTTP_HX_REQUEST="true")
    html = response.content.decode()
    assert "Welcome" in html and ticket.holder_name in html and "<html" not in html
    html = client.post(url, {"code": ticket.code}, HTTP_HX_REQUEST="true").content.decode()
    assert "Already checked in" in html
    # Works without JS: a normal POST renders the whole page with the result.
    html = client.post(url, {"code": "NOPE"}).content.decode()
    assert "Not valid" in html and "<html" in html
