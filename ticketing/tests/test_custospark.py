"""Custospark Events: orders pulled from their API (a fake server here), fees kept out of the
contribution, test orders handled, instalment buyers recorded by the Treasurer."""

from __future__ import annotations

import httpx
import pytest
from django.core.management import call_command
from django.urls import reverse

from events.tests.factories import make_event
from programme.context import ticket_url
from ticketing.models import InstalmentPayment, PartnerSale, TicketingLink
from ticketing.services import summary
from ticketing.sync import CustosparkError, fields_for, sync_link, ugx

pytestmark = pytest.mark.django_db
ADMIN = {"HTTP_HOST": "admin.localhost"}
PAGE = "https://events.custospark.com/e/cocis-dinner-2027"


@pytest.fixture(autouse=True)
def api_key(settings):
    settings.CUSTOSPARK_API_KEY = "csp_live_key"
    settings.CUSTOSPARK_API_URL = "https://api.custospark.test/api/v1"


@pytest.fixture
def link(organiser):
    event = make_event(owner=organiser, slug="dinner", contribution_target_ugx=1_000_000)
    return TicketingLink.objects.create(
        event=event, partner_event_ref="cocis-dinner-2027", link_url=PAGE
    )


EVENT = {"data": {"slug": "cocis-dinner-2027", "ticket_types": [
    {"id": 12, "code": "SINGLE", "name": "Single"}, {"id": 13, "code": "COUPLE", "name": "Couple"}]}}  # fmt: skip


def order(ref, status="PAID", **over):
    o = {"reference": ref, "status": status, "buyer_name": "Amani Kato",
         "buyer_email": "amani@example.org", "buyer_phone": "+256700000000",
         "subtotal": "120000.00", "buyer_processing_fee": "6000.00",
         "organizer_processing_fee": "0.00", "total": "126000.00", "currency": "UGX",
         "items": [{"kind": "TICKET", "ticket_type_id": 12, "quantity": 1}],
         "updated_at": "2027-01-10T10:00:00+03:00", "is_test": False, "mode": "LIVE"}  # fmt: skip
    o.update(over)
    return o


def fake(pages, calls=None, status=200):
    """A Custospark stand-in: /events/<slug> and paged /orders."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer csp_live_key"
        if calls is not None:
            calls.append(str(request.url))
        if status != 200:
            return httpx.Response(status, json={"message": "Unauthenticated."})
        if request.url.path.endswith("/events/cocis-dinner-2027"):
            return httpx.Response(200, json=EVENT)
        assert request.url.params["event_slug"] == "cocis-dinner-2027"
        page = int(request.url.params.get("page", 1))
        return httpx.Response(
            200, json={"data": pages[page - 1], "meta": {"current_page": page, "last_page": len(pages)}}
        )  # fmt: skip

    return httpx.Client(
        base_url="https://api.custospark.test/api/v1",
        headers={"Authorization": "Bearer csp_live_key"},
        transport=httpx.MockTransport(handler),
    )


def test_money_strings_become_whole_shillings():
    assert (ugx("105000.00"), ugx("500.50"), ugx(None), ugx("junk")) == (105000, 501, 0, 0)


def test_sync_stores_orders_with_fees_kept_apart_and_pages_through(link):
    calls: list[str] = []
    pages = [
        [order("CSE-1"), order("CSE-2", "PENDING", items=[{"kind": "TICKET", "ticket_type_id": 13, "quantity": 1}],
                               subtotal="200000.00")],
        [order("CSE-3", "EXPIRED")],  # an abandoned checkout we never listed: left out
    ]  # fmt: skip
    result = sync_link(link, fake(pages, calls))
    assert (result.created, result.updated) == (2, 0)
    assert any("page=2" in c for c in calls)
    paid = PartnerSale.objects.get(external_id="CSE-1")
    assert (paid.status, paid.ticket_type, paid.total_ugx, paid.paid_ugx, paid.fee_ugx) == (
        "paid", "Single", 120000, 120000, 6000)  # fmt: skip
    pending = PartnerSale.objects.get(external_id="CSE-2")
    assert (pending.ticket_type, pending.paid_ugx, pending.owed_ugx) == ("Couple", 0, 200000)
    assert not PartnerSale.objects.filter(external_id="CSE-3").exists()
    s = summary(link)
    # Fees never count: only the ticket value is received toward the contribution.
    assert (s.received_ugx, s.owed_ugx, s.contribution_ugx, s.fees_ugx) == (
        120000, 200000, 120000, 6000)  # fmt: skip
    link.refresh_from_db()
    assert link.last_sync_at is not None


def test_sync_is_idempotent_and_follows_status_changes(link):
    sync_link(link, fake([[order("CSE-1", "PENDING")]]))
    again = sync_link(link, fake([[order("CSE-1", "PENDING")]]))
    assert (again.created, again.updated, again.unchanged) == (0, 0, 1)
    sync_link(link, fake([[order("CSE-1", "PAID")]]))
    assert PartnerSale.objects.get().paid_ugx == 120000
    sync_link(link, fake([[order("CSE-1", "REFUNDED")]]))
    s = PartnerSale.objects.get()
    assert (s.status, s.owed_ugx) == ("refunded", 0)
    assert PartnerSale.objects.count() == 1 and summary(link).received_ugx == 0


def test_fee_the_committee_absorbs_comes_off_what_it_is_due():
    f = fields_for(order("X", organizer_processing_fee="6000.00", buyer_processing_fee="0.00"), {})
    assert (f["total_ugx"], f["fee_ugx"]) == (114000, 0)


def test_test_orders_count_only_with_a_test_key(link, settings):
    sync_link(link, fake([[order("CSE-T", is_test=True, mode="TEST")]]))
    assert PartnerSale.objects.get().is_test
    assert summary(link).received_ugx == 0  # live key: test orders never count
    settings.CUSTOSPARK_API_KEY = "csp_test_key"
    assert summary(link).received_ugx == 120000  # during the go-live test they do


def test_sync_errors_are_plain_language(link, settings):
    with pytest.raises(CustosparkError, match="refused the API key"):
        sync_link(link, fake([], status=401))
    with pytest.raises(CustosparkError, match="rate limit"):
        sync_link(link, fake([], status=429))
    settings.CUSTOSPARK_API_KEY = ""
    with pytest.raises(CustosparkError, match="No Custospark API key"):
        sync_link(link)


def test_command_without_a_key_does_nothing(settings, capsys):
    settings.CUSTOSPARK_API_KEY = ""
    call_command("sync_ticketing")
    assert "not set up" in capsys.readouterr().out


def test_buy_buttons_open_the_custospark_page(link):
    assert ticket_url(link.event) == PAGE


def test_connect_needs_the_slug_and_ticket_page(client, treasurer, organiser):
    event = make_event(owner=organiser, slug="dinner2")
    client.force_login(treasurer)
    url = reverse("ticketing:connect", args=["dinner2"])
    r = client.post(url, {"partner_event_ref": "cocis-dinner-2027"}, **ADMIN)
    assert r.status_code == 200 and not TicketingLink.objects.filter(event=event).exists()
    client.post(url, {"partner_event_ref": "cocis-dinner-2027", "link_url": PAGE}, **ADMIN)
    assert TicketingLink.objects.get(event=event).link_url == PAGE


def test_sync_now_button(client, link, organiser, student, monkeypatch):
    from ticketing import views

    monkeypatch.setattr(views, "sync_link", lambda lk: "1 new, 0 updated, 0 unchanged")
    url = reverse("ticketing:sync", args=["dinner"])
    client.force_login(student)
    assert client.post(url, **ADMIN).status_code == 403
    client.force_login(organiser)  # the Dinner's organiser may refresh their own sales
    r = client.post(url, follow=True, **ADMIN)
    assert "Synced with Custospark: 1 new" in r.content.decode()
    assert client.get(url, **ADMIN).status_code == 405


INSTALMENT = {"buyer_name": "Nakato Sarah", "buyer_phone": "0772000000", "ticket_type": "Single",
              "quantity": 1, "total_ugx": 120000, "first_payment_ugx": 20000, "method": "momo",
              "received_on": "2027-01-05", "consent": "on"}  # fmt: skip


def test_treasurer_records_instalments_until_paid(client, link, treasurer):
    client.force_login(treasurer)
    r = client.post(reverse("ticketing:instalment_new", args=["dinner"]), INSTALMENT, **ADMIN)
    sale = PartnerSale.objects.get(source=PartnerSale.Source.INSTALMENTS)
    assert r.status_code == 302 and (sale.status, sale.paid_ugx, sale.owed_ugx) == (
        "partial", 20000, 100000)  # fmt: skip
    url = reverse("ticketing:instalment", args=["dinner", sale.pk])
    over = client.post(
        url, {"amount_ugx": 150000, "method": "cash", "received_on": "2027-02-01"}, **ADMIN
    )
    assert over.status_code == 200 and InstalmentPayment.objects.count() == 1  # fmt: skip
    client.post(url, {"amount_ugx": 100000, "method": "cash", "received_on": "2027-02-01"}, **ADMIN)
    sale.refresh_from_db()
    assert (sale.status, sale.paid_ugx, sale.owed_ugx) == ("paid", 120000, 0)
    s = summary(link)
    assert (s.received_ugx, s.contribution_ugx, s.seats) == (120000, 120000, 1)
    # A sync never touches what the Treasurer recorded.
    sync_link(link, fake([[order(sale.external_id, "CANCELLED")]]))
    sale.refresh_from_db()
    assert sale.status == "paid"


def test_instalments_need_consent_and_the_treasurer(client, link, treasurer, organiser):
    client.force_login(treasurer)
    no_consent = {k: v for k, v in INSTALMENT.items() if k != "consent"}
    r = client.post(reverse("ticketing:instalment_new", args=["dinner"]), no_consent, **ADMIN)
    assert r.status_code == 200 and not PartnerSale.objects.exists()
    client.post(reverse("ticketing:instalment_new", args=["dinner"]), INSTALMENT, **ADMIN)
    sale = PartnerSale.objects.get()
    client.force_login(organiser)  # sees the plan, cannot record money
    assert (
        client.get(reverse("ticketing:instalment_new", args=["dinner"]), **ADMIN).status_code == 403
    )
    url = reverse("ticketing:instalment", args=["dinner", sale.pk])
    page = client.get(url, **ADMIN)
    assert page.status_code == 200 and "Record a payment" not in page.content.decode()
    client.post(url, {"amount_ugx": 1000, "method": "cash", "received_on": "2027-02-01"}, **ADMIN)
    assert InstalmentPayment.objects.count() == 1
