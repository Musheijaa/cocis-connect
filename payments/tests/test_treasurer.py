"""Donations (spec §8) and the Treasurer's donations page. Ticket money is the ticketing
partner's (ticketing/tests)."""

from __future__ import annotations

from datetime import datetime

import pytest
from django.urls import reverse
from freezegun import freeze_time

from payments.models import Donation
from programme.tests.conftest import EAT

pytestmark = pytest.mark.django_db
NOW = datetime(2027, 2, 1, 12, tzinfo=EAT)


@pytest.fixture(autouse=True)
def frozen():
    with freeze_time(NOW, tick=True):
        yield


def test_donations_area_is_treasurer_only(client, organiser, approver, treasurer, career_week):
    url = reverse("payments_manage:donations")
    for user in (organiser, approver):
        client.force_login(user)
        assert client.get(url).status_code == 403
    client.force_login(treasurer)
    assert client.get(url).status_code == 200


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
