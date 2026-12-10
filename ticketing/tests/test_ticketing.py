"""Ticketing partner: the signed webhook is the only way sales enter, it is idempotent and
order-safe, and only the right people see buyers' details."""

from __future__ import annotations

import json
import time

import pytest
from django.urls import reverse

from events.tests.factories import make_event
from ticketing.models import PartnerSale, TicketingLink
from ticketing.services import sign, summary

pytestmark = pytest.mark.django_db
SECRET = "test-secret-123"
ORIGIN = "https://tickets.partner.test"


@pytest.fixture(autouse=True)
def partner(settings):
    settings.TICKETING_WEBHOOK_SECRET = SECRET
    settings.TICKETING_EMBED_ORIGINS = [ORIGIN]


@pytest.fixture
def link(organiser):
    event = make_event(owner=organiser, slug="dinner", contribution_target_ugx=1_000_000)
    return TicketingLink.objects.create(
        event=event, partner_event_ref="EVT-1", embed_url=ORIGIN + "/embed/EVT-1"
    )


def sale(**over):
    s = {"id": "S1", "event_ref": "EVT-1", "status": "partial", "ticket_type": "Single", "quantity": 1,
         "total_ugx": 120000, "paid_ugx": 60000, "currency": "UGX",
         "buyer": {"name": "Amani Kato", "email": "amani@example.org", "phone": "0700000000"},
         "updated_at": "2027-01-10T10:00:00+03:00"}  # fmt: skip
    s.update(over)
    return s


def post(client, payload, delivery="D1", secret=SECRET, ts=None):
    body = json.dumps(payload).encode()
    ts = str(int(time.time()) if ts is None else ts)
    return client.post(
        reverse("ticketing_api:webhook"), body, content_type="application/json",
        HTTP_X_TICKETING_TIMESTAMP=ts, HTTP_X_TICKETING_DELIVERY=delivery,
        HTTP_X_TICKETING_SIGNATURE=sign(secret, ts, body),
    )  # fmt: skip


def test_signed_sale_is_stored(client, link):
    r = post(client, {"type": "sale.created", "sale": sale()})
    assert r.status_code == 200 and r.json()["result"] == "applied"
    s = PartnerSale.objects.get()
    assert (s.paid_ugx, s.owed_ugx, s.buyer_name) == (60000, 60000, "Amani Kato")


@pytest.mark.parametrize("kw", [{"secret": "wrong"}, {"ts": 1}])
def test_bad_signature_or_old_timestamp_is_refused(client, link, kw):
    assert post(client, {"type": "sale.created", "sale": sale()}, **kw).status_code == 401
    assert not PartnerSale.objects.exists()


def test_unsigned_is_refused(client, link):
    r = client.post(reverse("ticketing_api:webhook"), b"{}", content_type="application/json")
    assert r.status_code == 401


def test_without_a_secret_nothing_is_accepted(client, link, settings):
    settings.TICKETING_WEBHOOK_SECRET = ""
    assert post(client, {"type": "sale.created", "sale": sale()}).status_code == 503


def test_replayed_delivery_is_not_applied_twice(client, link):
    post(client, {"type": "sale.created", "sale": sale()}, delivery="D1")
    r = post(client, {"type": "sale.updated", "sale": sale(paid_ugx=120000, status="paid",
             updated_at="2027-01-11T10:00:00+03:00")}, delivery="D1")  # fmt: skip
    assert r.json()["result"] == "duplicate"
    assert PartnerSale.objects.get().paid_ugx == 60000


def test_older_update_never_overwrites_newer(client, link):
    post(client, {"type": "sale.updated", "sale": sale(status="paid", paid_ugx=120000,
         updated_at="2027-01-12T10:00:00+03:00")}, delivery="D2")  # fmt: skip
    r = post(client, {"type": "sale.updated", "sale": sale()}, delivery="D3")
    assert r.json()["result"] == "stale"
    assert PartnerSale.objects.get().status == "paid"


@pytest.mark.parametrize(
    "bad",
    [{"event_ref": "NOPE"}, {"status": "weird"}, {"paid_ugx": 200000}, {"total_ugx": -5},
     {"currency": "USD"}, {"updated_at": "2027-01-10T10:00:00"}, {"id": ""}],
)  # fmt: skip
def test_invalid_sales_are_refused(client, link, bad):
    r = post(client, {"type": "sale.created", "sale": sale(**bad)})
    assert r.status_code in (400, 422)
    assert not PartnerSale.objects.exists()


def test_summary_counts_only_live_sales_and_chosen_types(client, link):
    link.counting_ticket_types = "Single"
    link.save()
    post(client, {"type": "sale.created", "sale": sale()}, delivery="a")
    post(client, {"type": "sale.created", "sale": sale(id="S2", ticket_type="Guest", status="paid",
         total_ugx=50000, paid_ugx=50000)}, delivery="b")  # fmt: skip
    post(
        client,
        {"type": "sale.created", "sale": sale(id="S3", status="refunded", paid_ugx=0)},
        delivery="c",
    )
    s = summary(link)
    assert (s.received_ugx, s.owed_ugx, s.contribution_ugx, s.seats) == (110000, 60000, 60000, 1)
    assert s.percent == 6


def test_embed_shows_on_the_event_page_only_for_allowed_origins(client, link, settings):
    html = client.get(link.event.get_absolute_url()).content.decode()
    assert ORIGIN + "/embed/EVT-1" in html and "<iframe" in html
    settings.TICKETING_EMBED_ORIGINS = []
    html = client.get(link.event.get_absolute_url()).content.decode()
    assert "<iframe" not in html and "Tickets coming soon" in html


def test_csp_allows_the_partner_frame(client, link):
    from django.conf import settings as s

    assert "frame-src" in s.CONTENT_SECURITY_POLICY


def test_sales_page_permissions(client, link, treasurer, student, other_organiser, organiser):
    url = reverse("ticketing:sales", args=[link.event.slug])
    for user, code in ((student, 403), (other_organiser, 403), (organiser, 200), (treasurer, 200)):
        client.force_login(user)
        assert client.get(url, HTTP_HOST="admin.localhost").status_code == code, user.email
    client.force_login(organiser)
    assert (
        client.get(
            reverse("ticketing:connect", args=[link.event.slug]), HTTP_HOST="admin.localhost"
        ).status_code
        == 403
    )


def test_connect_rejects_an_unknown_embed_address(client, treasurer, organiser):
    event = make_event(owner=organiser, slug="fair")
    client.force_login(treasurer)
    r = client.post(
        reverse("ticketing:connect", args=["fair"]),
        {"partner_event_ref": "E9", "embed_kind": "script", "embed_url": "https://evil.test/x.js"},
        HTTP_HOST="admin.localhost",
    )
    assert r.status_code == 200 and not TicketingLink.objects.filter(event=event).exists()


def test_events_feed_lists_connected_events_without_personal_data(client, link):
    data = client.get(reverse("ticketing_api:events")).json()
    assert data["events"][0]["event_ref"] == "EVT-1"
    assert "buyer" not in json.dumps(data)
