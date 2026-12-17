"""FR-01..FR-05: home, calendar, event page, sharing, add-to-calendar."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.urls import reverse
from freezegun import freeze_time

from core.models import SiteSettings
from events.calendar import countdown_text, event_ics, google_calendar_url, month_grid
from events.models import Announcement, Event, EventSeries
from events.tests.factories import make_event

pytestmark = pytest.mark.django_db
EAT = ZoneInfo("Africa/Kampala")
S = Event.Status


def test_calendar_shows_only_published_upcoming_first(client, organiser):
    later = make_event(organiser, title="Later", starts_in=timedelta(days=10))
    sooner = make_event(organiser, title="Sooner", starts_in=timedelta(days=2))
    make_event(organiser, title="Draft one", status=S.DRAFT)
    make_event(organiser, title="Pending one", status=S.PENDING)
    make_event(organiser, title="Cancelled one", status=S.CANCELLED)
    make_event(organiser, title="Old one", starts_in=timedelta(days=-10))
    html = client.get(reverse("events:calendar")).content.decode()
    assert html.index(sooner.title) < html.index(later.title)
    for hidden in ("Draft one", "Pending one", "Cancelled one"):
        assert hidden not in html
    # One simple page (user, 10 Dec): past events sit under the coming ones; no filter form.
    assert html.index(later.title) < html.index("Past events") < html.index("Old one")
    assert 'aria-label="Filter events"' not in html and ">Upcoming</a>" not in html


def test_calendar_past_view(client, organiser):
    make_event(organiser, title="Old one", starts_in=timedelta(days=-10))
    html = client.get(reverse("events:calendar") + "?when=past").content.decode()
    assert "Old one" in html


def test_calendar_filters_by_type_and_audience(client, organiser):
    make_event(organiser, title="Tech for all", type=Event.Type.TECH)
    make_event(
        organiser,
        title="Social for finalists",
        type=Event.Type.SOCIAL,
        audience=Event.Audience.FINALISTS,
    )
    html = client.get(reverse("events:calendar") + "?type=social").content.decode()
    assert "Social for finalists" in html and "Tech for all" not in html
    html = client.get(reverse("events:calendar") + "?audience=all").content.decode()
    assert "Tech for all" in html and "Social for finalists" not in html


def test_calendar_ignores_bad_filter_values(client, organiser):
    make_event(organiser, title="Visible")
    response = client.get(reverse("events:calendar") + "?type=bogus&view=nope&month=2027-13")
    assert response.status_code == 200
    assert "Visible" in response.content.decode()


def test_calendar_month_view(client, organiser):
    make_event(organiser, title="March event", starts_at=datetime(2027, 3, 18, 9, tzinfo=EAT))
    make_event(organiser, title="April event", starts_at=datetime(2027, 4, 2, 9, tzinfo=EAT))
    html = client.get(reverse("events:calendar") + "?view=month&month=2027-03").content.decode()
    assert "March 2027" in html
    assert "March event" in html and "April event" not in html
    assert "month=2027-02" in html and "month=2027-04" in html


def test_month_grid_spans_multi_day_events(organiser):
    event = make_event(
        organiser, starts_at=datetime(2027, 4, 24, 8, tzinfo=EAT), duration=timedelta(hours=34)
    )
    weeks = month_grid(2027, 4, [event])
    days_with_event = [d.date.day for w in weeks for d in w if d.in_month and d.events]
    assert days_with_event == [24, 25]
    assert all(len(w) == 7 for w in weeks)


def test_event_page_shows_details_in_eat(client, organiser, other_organiser):
    event = make_event(
        organiser,
        title="Career Fair",
        co_organisers=[other_organiser],
        starts_at=datetime(2027, 3, 18, 9, tzinfo=EAT),
        duration=timedelta(hours=8),
        venue="CoCIS, Makerere University",
        map_url="https://maps.example.com/cocis",
    )
    event.programme_items.create(
        starts_at=datetime(2027, 3, 18, 14, tzinfo=EAT), title="Pitching", speaker="Panel"
    )
    Announcement.objects.create(event=event, title="Parking info", body="Use gate 2.", pinned=True)
    with freeze_time("2027-03-15 09:00:00+03:00"):
        html = client.get(event.get_absolute_url()).content.decode()
    assert "Thursday 18 March 2027, 09:00" in html and "17:00" in html and "EAT" in html
    assert "https://maps.example.com/cocis" in html
    assert "Pitching" in html and "14:00" in html
    assert "Parking info" in html
    assert "CoCIS Organising Committee" in html  # the committee, not members by name
    assert "Starts in 3 days" in html
    assert 'href="#gallery"' not in html


def test_past_event_shows_gallery_link_not_countdown(client, organiser):
    event = make_event(organiser, starts_in=timedelta(days=-3))
    html = client.get(event.get_absolute_url()).content.decode()
    assert 'href="#gallery"' in html
    assert "data-countdown" not in html


def test_unpublished_event_is_404_for_public_but_previewable_by_owner(
    client, organiser, other_organiser
):
    event = make_event(organiser, status=S.DRAFT)
    assert client.get(event.get_absolute_url()).status_code == 404
    client.force_login(other_organiser)
    assert client.get(event.get_absolute_url()).status_code == 404
    client.force_login(organiser)
    response = client.get(event.get_absolute_url())
    assert response.status_code == 200 and "Preview." in response.content.decode()


def test_cancelled_published_event_stays_visible_with_banner(client, organiser):
    event = make_event(organiser)
    event.status = S.CANCELLED
    event.cancellation_reason = "Rain"
    event.save()
    html = client.get(event.get_absolute_url()).content.decode()
    assert "This event has been cancelled." in html and "Rain" in html


def test_event_page_open_graph_and_share_buttons(client, organiser):
    event = make_event(organiser, title="Hack & Pitch", summary="Build things.")
    html = client.get(event.get_absolute_url()).content.decode()
    assert '<meta property="og:title" content="Hack &amp; Pitch">' in html
    assert '<meta property="og:description" content="Build things.">' in html
    assert 'name="twitter:card"' in html
    assert f'property="og:url" content="http://localhost:8000{event.get_absolute_url()}"' in html
    assert "https://wa.me/?text=" in html
    assert "https://twitter.com/intent/tweet?" in html
    assert "https://www.linkedin.com/sharing/share-offsite/?url=" in html


def test_ics_download(client, organiser):
    event = make_event(
        organiser,
        title="Dinner, Awards; Night",
        starts_at=datetime(2027, 3, 20, 18, 30, tzinfo=EAT),
        duration=timedelta(hours=4, minutes=30),
    )
    response = client.get(reverse("events:ics", args=[event.slug]))
    assert response["Content-Type"].startswith("text/calendar")
    body = response.content.decode()
    assert "DTSTART:20270320T153000Z" in body
    assert "DTEND:20270320T200000Z" in body
    assert "SUMMARY:Dinner\\, Awards\; Night" in body
    assert body.count("BEGIN:VEVENT") == 1
    assert all(len(line.encode()) <= 75 for line in body.split("\r\n"))


def test_ics_for_draft_is_404(client, organiser):
    event = make_event(organiser, status=S.DRAFT)
    assert client.get(reverse("events:ics", args=[event.slug])).status_code == 404


def test_google_calendar_link(organiser):
    event = make_event(
        organiser, starts_at=datetime(2027, 3, 18, 9, tzinfo=EAT), duration=timedelta(hours=8)
    )
    url = google_calendar_url(event)
    assert url.startswith("https://calendar.google.com/calendar/render?action=TEMPLATE")
    assert "dates=20270318T060000Z%2F20270318T140000Z" in url


def test_long_ics_lines_fold(organiser):
    event = make_event(organiser, summary="x" * 280)
    assert all(len(line.encode()) <= 75 for line in event_ics(event).split("\r\n"))


@pytest.mark.parametrize(
    "delta,expected",
    [
        (timedelta(days=3, hours=4), "Starts in 3 days, 4 hours"),
        (timedelta(days=1), "Starts in 1 day"),
        (timedelta(hours=2, minutes=5), "Starts in 2 hours, 5 minutes"),
        (timedelta(seconds=20), "Starts in 1 minute"),
        (timedelta(seconds=-1), ""),
    ],
)
def test_countdown_text(delta, expected):
    now = datetime(2027, 1, 1, tzinfo=EAT)
    assert countdown_text(now + delta, now) == expected


def test_home_shows_next_six_published_events_and_pinned_announcements(client, organiser):
    events = [
        make_event(organiser, title=f"Upcoming {i}", starts_in=timedelta(days=i + 1))
        for i in range(8)
    ]
    make_event(organiser, title="Secret draft", status=S.DRAFT)
    Announcement.objects.create(event=events[0], title="Pinned news", body="Hello", pinned=True)
    Announcement.objects.create(event=events[0], title="Unpinned news", body="Hello")
    html = client.get(reverse("core:home")).content.decode()
    for i in range(6):
        assert f"Upcoming {i}<" in html
    assert "Upcoming 6<" not in html and "Secret draft" not in html
    assert "Pinned news" in html and "Unpinned news" not in html


def test_home_featured_series_hero(client, organiser):
    series = EventSeries.objects.create(
        name="CoCIS Career Week 2027",
        slug="career-week-2027",
        year=2027,
        kind=EventSeries.Kind.CAREER_WEEK,
        description="Fair and Dinner.",
    )
    s = SiteSettings.load()
    s.featured_series = series
    s.save()
    html = client.get(reverse("core:home")).content.decode()
    # The hero shows only the photos' captions (user, Dec 2026); the featured series is in the nav.
    assert f'href="{series.get_absolute_url()}"' in html and "Featured" not in html


def test_slugs_are_unique(organiser):
    a = make_event(organiser, title="Same Title")
    b = make_event(organiser, title="Same Title")
    assert a.slug == "same-title" and b.slug == "same-title-2"


def test_home_news_shows_a_photo_per_item(client, career_week, settings, tmp_path):
    """Each pinned news item shows its own photo, else its event's picture."""
    from django.core.exceptions import ValidationError
    from django.core.files.base import ContentFile

    from core.tests.test_local_photos import jpeg
    from events.models import Announcement

    settings.MEDIA_ROOT = str(tmp_path)
    fair = career_week.fair_event
    item = Announcement.objects.create(
        event=fair, title="Doors open", body="Come early.", pinned=True
    )
    item.image.save("doors.jpg", ContentFile(jpeg()), save=False)
    with pytest.raises(ValidationError):
        item.full_clean()  # a photo needs alt text
    item.image_alt = "Students at the door"
    item.save()
    assert item.face.alt == "Students at the door" and item.renditions
    html = client.get(reverse("core:home")).content.decode()
    assert "Doors open" in html and item.renditions["480"].split("/")[-1] in html


def test_event_page_names_the_organising_committee_not_people(client, organiser):
    from core.models import SiteSettings

    event = make_event(organiser, title="Tech talk")
    html = client.get(event.get_absolute_url()).content.decode()
    assert "CoCIS Organising Committee" in html
    assert organiser.full_name not in html  # members' names stay private
    s = SiteSettings.load()
    s.organiser_name = "CoCIS Guild Committee"
    s.save()
    assert "CoCIS Guild Committee" in client.get(event.get_absolute_url()).content.decode()
