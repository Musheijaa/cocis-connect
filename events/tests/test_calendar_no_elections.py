"""Elections are on CoCIS Decides, not in the events calendar (user, 10 Dec 2026)."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from events.models import Event

pytestmark = pytest.mark.django_db


def test_calendar_leaves_out_election_events(client, organiser):
    start = timezone.now() + timedelta(days=5)
    for title, kind in (("Polling day", "elections"), ("Tech talk", "tech")):
        Event.objects.create(
            title=title, type=kind, starts_at=start, ends_at=start + timedelta(hours=2),
            venue="CoCIS", owner=organiser, status="published", published_at=timezone.now(),
        )  # fmt: skip
    for query in ({}, {"view": "month", "month": start.strftime("%Y-%m")}, {"type": "elections"}):
        html = client.get(reverse("events:calendar"), query).content.decode()
        assert "Polling day" not in html
    html = client.get(reverse("events:calendar")).content.decode()
    assert "Tech talk" in html and 'value="elections"' not in html
    # The election event still has its own page.
    assert client.get(Event.objects.get(title="Polling day").get_absolute_url()).status_code == 200
