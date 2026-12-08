"""CW-02: get_up_next around each date boundary."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from django.urls import reverse
from freezegun import freeze_time

from core.models import SiteSettings
from events.models import Event
from events.tests.factories import make_event
from events.upnext import get_up_next
from programme.tests.conftest import DINNER_END, DINNER_START, EAT, FAIR_END, FAIR_START

pytestmark = pytest.mark.django_db
SECOND = timedelta(seconds=1)


@pytest.mark.parametrize(
    "now,expected",
    [
        (datetime(2027, 1, 1, tzinfo=EAT), "Career Fair"),
        (FAIR_START - SECOND, "Career Fair"),
        (FAIR_START, "Career Fair"),  # started but not ended: still up next
        (FAIR_END - SECOND, "Career Fair"),
        (FAIR_END, "Finalists' Dinner"),  # the Fair has ended
        (DINNER_START, "Finalists' Dinner"),
        (DINNER_END - SECOND, "Finalists' Dinner"),
        (DINNER_END, None),
    ],
)
def test_boundaries(career_week, now, expected):
    result = get_up_next(now)
    assert (result.title if result else None) == expected


def test_after_the_dinner_returns_the_next_event(career_week, organiser):
    make_event(organiser, title="Graduation Party", starts_at=datetime(2027, 4, 2, 18, tzinfo=EAT))
    assert get_up_next(DINNER_END).title == "Graduation Party"


def test_prefers_featured_series_over_a_sooner_event(career_week, organiser):
    make_event(organiser, title="Tech Talk", starts_at=datetime(2027, 2, 11, 16, tzinfo=EAT))
    assert get_up_next(datetime(2027, 2, 1, tzinfo=EAT)).title == "Career Fair"


def test_without_featured_series_returns_soonest(career_week, organiser):
    settings_obj = SiteSettings.load()
    settings_obj.featured_series = None
    settings_obj.save()
    make_event(organiser, title="Tech Talk", starts_at=datetime(2027, 2, 11, 16, tzinfo=EAT))
    assert get_up_next(datetime(2027, 2, 1, tzinfo=EAT)).title == "Tech Talk"


def test_ignores_unpublished_and_cancelled(career_week):
    Event.objects.filter(title="Career Fair").update(status=Event.Status.CANCELLED)
    assert get_up_next(datetime(2027, 1, 1, tzinfo=EAT)).title == "Finalists' Dinner"
    Event.objects.filter(title="Finalists' Dinner").update(status=Event.Status.DRAFT)
    assert get_up_next(datetime(2027, 1, 1, tzinfo=EAT)) is None


def test_scoped_to_a_series(career_week, organiser):
    make_event(organiser, title="Tech Talk", starts_at=datetime(2027, 3, 1, tzinfo=EAT))
    assert (
        get_up_next(datetime(2027, 3, 19, tzinfo=EAT), series=career_week).title
        == "Finalists' Dinner"
    )


def test_home_and_series_pages_show_up_next(client, career_week):
    with freeze_time(FAIR_END + timedelta(hours=1)):
        home = client.get(reverse("core:home")).content.decode()
        series = client.get(reverse("programme:series", args=[career_week.slug])).content.decode()
    assert "Up next" in home and "Finalists&#x27; Dinner" in home
    assert "Up next:" in series and "Finalists&#x27; Dinner" in series
