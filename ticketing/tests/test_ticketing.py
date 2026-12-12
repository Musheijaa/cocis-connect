"""Ticketing: tickets are sold on the partner's own page (Custospark Events). The site keeps
only where each event's ticket buttons go (user decision 2026-12-12)."""

from __future__ import annotations

import pytest
from django.urls import reverse

from events.tests.factories import make_event
from ticketing.models import TicketingLink
from ticketing.tests.factories import TICKET_PAGE, connect

pytestmark = pytest.mark.django_db
ORIGIN = "https://tickets.partner.test"
ADMIN = {"HTTP_HOST": "admin.localhost"}


def test_linked_event_page_sends_buyers_to_the_ticket_page(client, organiser):
    event = make_event(owner=organiser, slug="dinner", is_paid=True)
    connect(event)
    html = client.get(event.get_absolute_url()).content.decode()
    assert TICKET_PAGE in html and "Tickets are on sale" in html


def test_unlinked_paid_event_says_coming_soon(client, organiser):
    event = make_event(owner=organiser, slug="dinner", is_paid=True)
    TicketingLink.objects.create(event=event)
    assert "Tickets coming soon" in client.get(event.get_absolute_url()).content.decode()


def test_embed_shows_only_for_allowed_origins(client, organiser, settings):
    settings.TICKETING_EMBED_ORIGINS = [ORIGIN]
    event = make_event(owner=organiser, slug="dinner", is_paid=True)
    TicketingLink.objects.create(event=event, embed_url=ORIGIN + "/embed/1")
    assert "<iframe" in client.get(event.get_absolute_url()).content.decode()
    settings.TICKETING_EMBED_ORIGINS = []
    assert "<iframe" not in client.get(event.get_absolute_url()).content.decode()


def test_only_the_super_admin_sets_ticket_pages(client, organiser, approver, super_admin):
    make_event(owner=organiser, slug="fair")
    url = reverse("ticketing:connect", args=["fair"])
    for user in (organiser, approver):
        client.force_login(user)
        assert client.get(url, **ADMIN).status_code == 403, user.email
        assert client.get(reverse("ticketing:index"), **ADMIN).status_code == 403
    client.force_login(super_admin)
    assert client.get(reverse("ticketing:index"), **ADMIN).status_code == 200


def test_super_admin_links_and_unlinks_a_ticket_page(client, organiser, super_admin):
    event = make_event(owner=organiser, slug="fair")
    client.force_login(super_admin)
    url = reverse("ticketing:connect", args=["fair"])
    r = client.post(url, {"link_url": "http://insecure.test/e"}, **ADMIN)
    assert r.status_code == 200 and not TicketingLink.objects.filter(event=event).exists()
    client.post(url, {"link_url": "https://events.custospark.com/events/x/y"}, **ADMIN)
    assert TicketingLink.objects.get(event=event).link_url.endswith("/x/y")
    client.post(url, {"remove": "1"}, **ADMIN)
    assert not TicketingLink.objects.filter(event=event).exists()


def test_old_sales_and_money_addresses_are_gone(client):
    for path in ("/api/ticketing/webhook/", "/api/ticketing/events/", "/manage/finance/"):
        assert client.get(path).status_code == 404, path
