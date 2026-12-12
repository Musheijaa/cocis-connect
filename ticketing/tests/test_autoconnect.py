"""Auto-connect: from the key alone, the site finds the Dinner on Custospark, fixes it once, and
turns the buttons on only with a LIVE key and a PUBLISHED event."""

from __future__ import annotations

import json
from datetime import timedelta

import httpx
import pytest
from django.utils import timezone

from events.tests.factories import make_event
from programme.context import ticket_url
from ticketing import autoconnect as ac
from ticketing.models import TicketingLink

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def api_key(settings):
    settings.CUSTOSPARK_API_KEY = "csp_key"
    settings.CUSTOSPARK_FEE_BEARER = "CUSTOMER"
    settings.DINNER_TICKET_TYPES = "Single:120000,Couple:200000,Alumni:150000"


@pytest.fixture
def dinner(organiser):
    start = (timezone.now() + timedelta(days=90)).replace(microsecond=0)
    return make_event(owner=organiser, slug="dinner", starts_at=start, duration=timedelta(hours=8))


class Fake:
    """Custospark stand-in that records writes."""

    def __init__(self, mode="LIVE", status="PUBLISHED", org="cocis", slug="cocis-finalists-dinner",
                 refuse_writes=False):  # fmt: skip
        self.mode, self.org, self.refuse = mode, org, refuse_writes
        self.event = {"slug": slug, "title": "CoCIS Dinner", "status": status,
                      "starts_at": "2027-03-18T18:00:00+03:00", "ends_at": "2027-03-18T23:00:00+03:00",
                      "processing_fee_bearer": "ORGANIZER",
                      "ticket_types": [{"name": "Single", "price": "120000.00"},
                                       {"name": "Couple", "price": "200000.00"}]}  # fmt: skip
        self.writes: list[tuple[str, str, dict]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api/v1")
        if request.method != "GET":
            if self.refuse:
                return httpx.Response(422, json={"message": "Event has sales."})
            body = json.loads(request.content)
            self.writes.append((request.method, path, body))
            if request.method == "PATCH":
                self.event.update(body)
            else:
                self.event["ticket_types"].append(body)
            return httpx.Response(200, json={"data": {}})
        if path == "/auth/me":
            return httpx.Response(200, json={"data": {"tenant": {"name": self.org.title(), "slug": self.org}},
                                             "api_key": {"mode": self.mode}})  # fmt: skip
        if path == "/events":
            return httpx.Response(200, json={"data": [
                {"slug": "career-fair", "title": "Career Fair", "status": "PUBLISHED"}, self.event]})  # fmt: skip
        return httpx.Response(200, json={"data": self.event})

    def install(self, monkeypatch):
        monkeypatch.setattr(ac, "_client", lambda: httpx.Client(
            base_url="https://api.test/api/v1", transport=httpx.MockTransport(self.handler)))  # fmt: skip
        return self


def test_live_key_fixes_the_event_once_and_turns_buttons_on(dinner, monkeypatch):
    fake = Fake().install(monkeypatch)
    report = ac.autoconnect(dinner)
    link = TicketingLink.objects.get(event=dinner)
    page = "https://events.custospark.com/events/cocis/cocis-finalists-dinner"
    assert (link.partner_event_ref, link.link_url) == ("cocis-finalists-dinner", page)
    assert ticket_url(dinner) == page and "buttons on" in report
    patch = next(b for m, _, b in fake.writes if m == "PATCH")
    assert patch["starts_at"] == timezone.localtime(dinner.starts_at).isoformat()
    assert patch["processing_fee_bearer"] == "CUSTOMER"
    added = [b for m, _, b in fake.writes if m == "POST"]
    assert [(b["name"], b["price"]) for b in added] == [("Alumni", 150000)]  # prices kept
    assert link.counting_ticket_types == "Single, Couple, Alumni"

    fake.writes.clear()
    assert "no changes" in ac.autoconnect(dinner)  # later runs never touch the event again
    assert fake.writes == []


def test_a_hand_set_link_is_kept_and_its_event_still_fixed_once(dinner, monkeypatch):
    page = "https://events.custospark.com/events/cocis/cocis-finalists-dinner"
    TicketingLink.objects.create(
        event=dinner, partner_event_ref="cocis-finalists-dinner", link_url=page
    )
    fake = Fake(mode="TEST").install(monkeypatch)  # a test key never switches buttons off
    ac.autoconnect(dinner)
    link = TicketingLink.objects.get(event=dinner)
    assert link.link_url == page and link.aligned_ref == "cocis-finalists-dinner"
    assert any(m == "PATCH" for m, _, _ in fake.writes)  # fixed although connected by hand


def test_no_dinner_in_the_key_organisation_leaves_a_hand_set_link_alone(dinner, monkeypatch):
    page = "https://events.custospark.com/events/cocis/cocis-finalists-dinner"
    TicketingLink.objects.create(
        event=dinner, partner_event_ref="cocis-finalists-dinner", link_url=page
    )
    fake = Fake(slug="gala")
    fake.event["title"] = "Gala"
    fake.install(monkeypatch)
    ac.autoconnect(dinner)
    assert TicketingLink.objects.get(event=dinner).link_url == page


def test_test_key_or_draft_event_keeps_buttons_off(dinner, monkeypatch):
    Fake(mode="TEST").install(monkeypatch)
    ac.autoconnect(dinner)
    assert TicketingLink.objects.get(event=dinner).link_url == ""
    TicketingLink.objects.all().delete()
    Fake(status="DRAFT").install(monkeypatch)
    ac.autoconnect(dinner)
    link = TicketingLink.objects.get(event=dinner)
    assert link.link_url == "" and link.partner_event_ref == "cocis-finalists-dinner"


def test_a_new_key_moves_the_connection_to_its_organisation(dinner, monkeypatch):
    TicketingLink.objects.create(event=dinner, partner_event_ref="cocis-dinner-2027", link_url="")
    Fake(org="cocis", slug="cocis-class-of-2027-finalists-dinner").install(monkeypatch)
    ac.autoconnect(dinner)
    link = TicketingLink.objects.get(event=dinner)
    assert link.partner_event_ref == "cocis-class-of-2027-finalists-dinner" and link.link_url


def test_refused_fixes_do_not_block_the_connection(dinner, monkeypatch):
    Fake(refuse_writes=True).install(monkeypatch)
    report = ac.autoconnect(dinner)
    assert "could not update the event" in report
    link = TicketingLink.objects.get(event=dinner)
    assert link.link_url and link.aligned_ref == ""  # still sells; the fix is retried next run


def test_nothing_to_connect(dinner, monkeypatch, settings):
    fake = Fake(slug="gala-2027").install(monkeypatch)
    fake.event["title"] = "Gala"
    assert "no Dinner event" in ac.autoconnect(dinner)
    settings.CUSTOSPARK_API_KEY = ""
    assert ac.autoconnect(dinner) == "no Custospark key"
