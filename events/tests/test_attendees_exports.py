"""Attendees, FR-09 CSV exports and FR-13 announcements: who can see what."""

from __future__ import annotations

import csv
import io

import pytest
from django.urls import reverse
from django.utils import timezone

from core.csvexport import cell
from core.models import AuditLog
from events.models import RSVP, Announcement
from events.tests.factories import make_event
from payments.models import Donation
from tickets.services import mark_order_paid
from tickets.tests.factories import make_ticket_type, order_for, paid_event

pytestmark = pytest.mark.django_db


def rows(response) -> list[dict]:
    text = b"".join(
        response.streaming_content if response.streaming else [response.content]
    ).decode()
    return list(csv.DictReader(io.StringIO(text.lstrip("﻿"))))


@pytest.fixture
def sold(organiser, treasurer):
    event = paid_event(organiser, title="Gala")
    tt = make_ticket_type(event, name="Guest")
    order = order_for(event, tt, 2)
    mark_order_paid(order, actor=treasurer, reason="cash")
    RSVP.objects.create(event=event, name="=HYPERLINK(evil)", email="r@example.com", attended=True)
    return event


@pytest.mark.parametrize("kind", ["attendees", "tickets", "payments"])
def test_organiser_cannot_see_another_organisers_attendees(
    client, sold, other_organiser, student, approver, kind
):
    for user in (other_organiser, student, approver):
        client.force_login(user)
        assert client.get(reverse("events_manage:attendees", args=[sold.slug])).status_code == 403
        assert (
            client.get(reverse("events_manage:export", args=[sold.slug, kind])).status_code == 403
        )


@pytest.mark.parametrize("fixture", ["organiser", "treasurer", "super_admin"])
def test_owner_treasurer_and_super_admin_export(client, request, sold, fixture):
    client.force_login(request.getfixturevalue(fixture))
    assert client.get(reverse("events_manage:attendees", args=[sold.slug])).status_code == 200
    response = client.get(reverse("events_manage:export", args=[sold.slug, "attendees"]))
    assert response["Content-Type"].startswith("text/csv")
    data = rows(response)
    assert [r["source"] for r in data] == ["RSVP", "Ticket", "Ticket"]
    assert data[0]["name"] == "'=HYPERLINK(evil)"  # CSV injection neutralised
    assert data[0]["attended"] == "yes"
    assert AuditLog.objects.filter(action="export.downloaded").exists()


def test_tickets_and_payments_csv_content(client, sold, organiser):
    client.force_login(organiser)
    tickets = rows(client.get(reverse("events_manage:export", args=[sold.slug, "tickets"])))
    assert len(tickets) == 2 and {t["ticket_type"] for t in tickets} == {"Guest"}
    payments = rows(client.get(reverse("events_manage:export", args=[sold.slug, "payments"])))
    assert payments[0]["kind"] == "Order" and payments[0]["amount_ugx"] == "100000"
    assert payments[0]["status"] == "Paid"


def test_unknown_export_is_404(client, sold, organiser):
    client.force_login(organiser)
    assert (
        client.get(reverse("events_manage:export", args=[sold.slug, "secrets"])).status_code == 404
    )


def test_treasurer_global_exports(client, sold, treasurer, organiser, career_week):
    Donation.objects.create(
        series=career_week,
        name="Ann",
        email="ann@example.com",
        amount_ugx=50_000,
        provider="manual",
        status=Donation.Status.PAID,
        paid_at=timezone.now(),
    )
    for name in ("export_payments", "export_donations"):
        client.force_login(organiser)
        assert client.get(reverse(f"payments_manage:{name}")).status_code == 403
        client.force_login(treasurer)
        assert client.get(reverse(f"payments_manage:{name}")).status_code == 200
    donations = rows(client.get(reverse("payments_manage:export_donations")))
    assert donations[0]["amount_ugx"] == "50000" and donations[0]["status"] == "Received"
    payments = rows(client.get(reverse("payments_manage:export_payments")))
    assert payments[0]["event"] == "Gala"


def test_mark_rsvp_attended(client, sold, organiser):
    rsvp = RSVP.objects.get(event=sold)
    client.force_login(organiser)
    client.post(
        reverse("events_manage:rsvp_attended", args=[sold.slug, rsvp.pk]), {"attended": "0"}
    )
    rsvp.refresh_from_db()
    assert rsvp.attended is False


def test_cell_formatting():
    assert cell(None) == "" and cell(True) == "yes" and cell(5) == "5" and cell(-5) == "-5"
    assert cell("+256 700") == "'+256 700" and cell("@x") == "'@x" and cell("Ann") == "Ann"


# --- announcements ---------------------------------------------------------------------------


def test_organiser_posts_pinned_announcement_shown_on_event_and_home(client, organiser):
    event = make_event(organiser, title="Hack night")
    client.force_login(organiser)
    url = reverse("events_manage:announcements", args=[event.slug])
    now = timezone.localtime().strftime("%Y-%m-%dT%H:%M")
    response = client.post(
        url, {"title": "Room change", "body": "Now in Lab 3", "pinned": "on", "published_at": now}
    )
    assert response.status_code == 302
    client.logout()
    assert "Room change" in client.get(event.get_absolute_url()).content.decode()
    assert "Room change" in client.get(reverse("core:home")).content.decode()


def test_other_organiser_cannot_post_or_delete(client, organiser, other_organiser):
    event = make_event(organiser)
    item = Announcement.objects.create(event=event, title="Hi", body="x")
    client.force_login(other_organiser)
    assert client.get(reverse("events_manage:announcements", args=[event.slug])).status_code == 403
    assert (
        client.post(
            reverse("events_manage:announcement_delete", args=[event.slug, item.pk])
        ).status_code
        == 403
    )
    assert Announcement.objects.filter(pk=item.pk).exists()
