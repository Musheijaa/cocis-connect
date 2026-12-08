"""CoCIS Decides as an information page (PLAN.md 2026-12-08): voting details, positions and
candidate names on the election's event page; neutral (EL-04): random order, no sponsors,
never featured on Home; edited only by the event's organisers."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from core.models import AuditLog, SiteSettings
from elections.models import ElectionInfo, ElectionPosition
from events.models import Event, EventSeries
from events.tests.factories import make_event
from sponsors.tests.test_sponsors import sponsorship, tiers  # noqa: F401

pytestmark = pytest.mark.django_db
NAMES = ["Amani", "Brenda", "Collins", "Diana", "Edgar", "Faith"]


@pytest.fixture
def election(organiser):
    series = EventSeries.objects.create(
        name="CoCIS Decides 2027", slug="decides-2027", year=2027, kind=EventSeries.Kind.ELECTIONS
    )
    event = make_event(
        organiser, title="CoCIS Decides 2027", series=series, type=Event.Type.ELECTIONS
    )
    ElectionInfo.objects.create(
        event=event,
        how_to_vote="Vote at Block A, 8am to 5pm.",
        who_can_vote="All CoCIS students",
        commission_contact="ec@example.com",
    )
    ElectionPosition.objects.create(
        event=event, title="President", candidate_names="\n".join(NAMES)
    )
    make_event(
        organiser,
        title="Presidential debate",
        series=series,
        type=Event.Type.ELECTIONS,
        starts_in=timedelta(days=3),
    )
    return event


def test_event_page_tells_people_how_and_where_to_vote(client, election):
    html = client.get(election.get_absolute_url()).content.decode()
    for text in (
        "How to vote",
        "Vote at Block A",
        "All CoCIS students",
        "President",
        "Amani",
        "Presidential debate",
        "ec@example.com",
    ):
        assert text in html
    assert "Official results" not in html
    ElectionInfo.objects.filter(event=election).update(results_url="https://ec.example.com/results")
    assert (
        "https://ec.example.com/results" in client.get(election.get_absolute_url()).content.decode()
    )


def test_candidate_names_in_random_order(client, election):
    orders = set()
    for _ in range(25):
        html = client.get(election.get_absolute_url()).content.decode()
        orders.add(tuple(sorted(NAMES, key=html.index)))
    assert len(orders) > 1


def test_no_sponsors_on_election_pages(client, election, tiers):  # noqa: F811
    sponsorship(election.series, tiers[1], "Kivu Cloud")
    other = EventSeries.objects.create(name="Other", slug="other-2027", year=2027)
    sponsorship(other, tiers[2], "Nile Fintech")
    election.series = None
    election.save()  # even outside an elections series, an Elections event shows no sponsors
    html = client.get(election.get_absolute_url()).content.decode()
    assert "Kivu Cloud" not in html and "Nile Fintech" not in html


def test_never_featured_on_home(client, election, career_week):
    s = SiteSettings.load()
    s.featured_series = election.series
    with pytest.raises(ValidationError):
        s.full_clean()
    s.save()  # even if set directly
    html = client.get(reverse("core:home")).content.decode()
    assert "CoCIS Decides 2027" not in html and "Presidential debate" not in html


def test_decides_lists_upcoming_and_past(client, election, organiser):
    past = make_event(
        organiser,
        title="CoCIS Decides 2025",
        type=Event.Type.ELECTIONS,
        starts_in=timedelta(days=-400),
    )
    ElectionInfo.objects.create(
        event=past, how_to_vote="x", results_url="https://ec.example.com/2025"
    )
    html = client.get(reverse("elections:decides")).content.decode()
    assert (
        "CoCIS Decides 2027" in html
        and "CoCIS Decides 2025" in html
        and "ec.example.com/2025" in html
    )
    assert (
        html.index("CoCIS Decides 2027")
        < html.index("Past elections")
        < html.index("CoCIS Decides 2025")
    )


def test_only_the_events_organisers_edit_details(
    client, election, organiser, other_organiser, student, approver
):
    url = reverse("elections_manage:details", args=[election.slug])
    for user in (other_organiser, student, approver):
        client.force_login(user)
        assert client.get(url).status_code == 403
    client.force_login(organiser)
    assert client.get(url).status_code == 200
    data = {
        "who_can_vote": "Everyone",
        "how_to_vote": "Block B",
        "commission_contact": "",
        "results_url": "",
        "election_positions-TOTAL_FORMS": "2",
        "election_positions-INITIAL_FORMS": "1",
        "election_positions-MIN_NUM_FORMS": "0",
        "election_positions-MAX_NUM_FORMS": "1000",
        "election_positions-0-id": str(election.election_positions.get().pk),
        "election_positions-0-event": str(election.pk),
        "election_positions-0-title": "President",
        "election_positions-0-candidate_names": "Amani\nBrenda",
        "election_positions-0-order": "0",
        "election_positions-1-title": "Treasurer",
        "election_positions-1-candidate_names": "Joel",
        "election_positions-1-order": "1",
    }
    assert client.post(url, data).status_code == 302
    election.refresh_from_db()
    assert election.election_info.how_to_vote == "Block B"
    assert [p.candidates for p in election.election_positions.all()] == [
        ["Amani", "Brenda"],
        ["Joel"],
    ]
    assert AuditLog.objects.filter(action="election.details_updated", actor=organiser).exists()


def test_details_only_for_election_events(client, organiser):
    talk = make_event(organiser, type=Event.Type.TECH)
    client.force_login(organiser)
    assert client.get(reverse("elections_manage:details", args=[talk.slug])).status_code == 404
