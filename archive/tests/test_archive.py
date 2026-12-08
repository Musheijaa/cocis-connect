"""FR-14 archive and galleries, FR-15 impact reports and page views, FR-18 search."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone

from archive.models import GalleryImage
from core.models import PageView
from core.pageviews import record_view, views_for
from core.search import search
from events.models import RSVP, EventSeries
from events.tests.factories import make_event
from events.tests.test_images import jpeg
from football.models import Tournament
from payments.models import Donation
from programme.models import AwardCategory, Nominee, Project
from sponsors.tests.test_sponsors import sponsorship, tiers  # noqa: F401
from tickets.services import check_in, mark_order_paid
from tickets.tests.factories import make_ticket_type, order_for, paid_event

pytestmark = pytest.mark.django_db
AGO = timedelta(days=-30)


def photo_post(**extra):
    return {
        "image": jpeg(800, 600),
        "alt_text": "Students at the stand",
        "caption": "",
        "order": "0",
        **extra,
    }


# --- galleries -------------------------------------------------------------------------------


def test_organiser_uploads_photo_shown_on_past_event_and_archive(client, organiser):
    event = make_event(organiser, title="Hack night", starts_in=AGO)
    client.force_login(organiser)
    url = reverse("archive_manage:event_gallery", args=[event.slug])
    assert client.post(url, photo_post()).status_code == 302
    photo = GalleryImage.objects.get(event=event)
    assert photo.renditions  # WebP renditions made on upload
    client.logout()
    html = client.get(event.get_absolute_url()).content.decode()
    assert 'alt="Students at the stand"' in html
    archive = client.get(reverse("archive:archive")).content.decode()
    assert "Hack night" in archive and "1 photo" in archive


def test_alt_text_required_and_images_only(client, organiser):
    event = make_event(organiser, starts_in=AGO)
    client.force_login(organiser)
    url = reverse("archive_manage:event_gallery", args=[event.slug])
    assert client.post(url, photo_post(alt_text="")).status_code == 200
    bad = SimpleUploadedFile("x.jpg", b"not an image", "image/jpeg")
    assert client.post(url, photo_post(image=bad)).status_code == 200
    assert not GalleryImage.objects.exists()


def test_only_the_events_organisers_manage_its_gallery(
    client, organiser, other_organiser, treasurer
):
    event = make_event(organiser, starts_in=AGO)
    photo = GalleryImage.objects.create(event=event, image=jpeg(), alt_text="x")
    for user in (other_organiser, treasurer):
        client.force_login(user)
        assert (
            client.get(reverse("archive_manage:event_gallery", args=[event.slug])).status_code
            == 403
        )
        assert (
            client.post(reverse("archive_manage:photo_delete", args=[photo.pk])).status_code == 403
        )
    client.force_login(organiser)
    client.post(reverse("archive_manage:photo_delete", args=[photo.pk]))
    assert not GalleryImage.objects.exists()


def test_photo_belongs_to_event_or_series_not_both(organiser):
    event = make_event(organiser)
    with pytest.raises(IntegrityError):
        GalleryImage.objects.create(
            event=event,
            series=EventSeries.objects.create(name="S", slug="s", year=2027),
            image=jpeg(),
            alt_text="x",
        )


def test_tournament_gallery_by_tournament_organisers(client, organiser, other_organiser):
    series = EventSeries.objects.create(
        name="Cup 2026", slug="cup-2026", year=2026, kind=EventSeries.Kind.FOOTBALL
    )
    t = Tournament.objects.create(
        series=series,
        year=2026,
        starts_on=timezone.localdate(),
        registration_deadline=timezone.now(),
        ends_on=timezone.localdate(),
        is_published=True,
    )
    t.organisers.add(organiser)
    url = reverse("archive_manage:tournament_gallery", args=[2026])
    client.force_login(other_organiser)
    assert client.get(url).status_code == 403
    client.force_login(organiser)
    assert client.post(url, photo_post(alt_text="Final whistle")).status_code == 302
    assert "Final whistle" in client.get(t.get_absolute_url()).content.decode()


def test_past_event_shows_winners(client, organiser):
    dinner = make_event(organiser, title="Dinner", starts_in=AGO)
    cat = AwardCategory.objects.create(event=dinner, name="Best Project")
    Nominee.objects.create(category=cat, name="Team Kasa", is_winner=True)
    Nominee.objects.create(category=cat, name="Team Loser")
    html = client.get(dinner.get_absolute_url()).content.decode()
    assert "Winners" in html and "Team Kasa" in html and "Team Loser" not in html


def test_archive_lists_only_past_published_events(client, organiser):
    make_event(organiser, title="Old talk", starts_in=AGO)
    make_event(organiser, title="Future talk")
    make_event(organiser, title="Secret draft", starts_in=AGO, status="draft")
    html = client.get(reverse("archive:archive")).content.decode()
    assert "Old talk" in html and "Future talk" not in html and "Secret draft" not in html


# --- page views and impact -------------------------------------------------------------------


def test_page_views_counted_per_day_without_bots_or_previews(client, organiser):
    event = make_event(organiser)
    for _ in range(3):
        client.get(event.get_absolute_url())
    client.get(event.get_absolute_url(), HTTP_USER_AGENT="Googlebot/2.1")
    client.get(event.get_absolute_url(), HTTP_HX_REQUEST="true")
    draft = make_event(organiser, status="draft")
    client.force_login(organiser)
    client.get(draft.get_absolute_url())
    assert PageView.objects.get().count == 3
    assert views_for([event]) == 3 and views_for([draft]) == 0


def test_record_view_creates_then_increments(organiser):
    event = make_event(organiser)
    request = RequestFactory().get("/")
    record_view(request, event)
    record_view(request, event)
    assert PageView.objects.get(object_id=event.pk).count == 2


@pytest.fixture
def busy_series(organiser, treasurer, tiers):  # noqa: F811
    series = EventSeries.objects.create(name="Week 2027", slug="week-2027", year=2027)
    event = paid_event(organiser, title="Gala", series=series)
    tt = make_ticket_type(event, price_ugx=40_000)
    order = order_for(event, tt, 3)
    mark_order_paid(order, actor=treasurer, reason="cash")
    check_in(event, order.tickets.first().code, organiser)
    talk = make_event(organiser, title="Talk", series=series)
    RSVP.objects.create(event=talk, name="A", email="a@example.com", attended=True)
    RSVP.objects.create(event=talk, name="B", email="b@example.com")
    PageView.objects.create(
        object_type="events.event", object_id=event.pk, date=timezone.localdate(), count=7
    )
    PageView.objects.create(
        object_type="events.eventseries", object_id=series.pk, date=timezone.localdate(), count=5
    )
    Donation.objects.create(
        series=series,
        email="d@example.com",
        amount_ugx=20_000,
        provider="manual",
        status=Donation.Status.PAID,
        paid_at=timezone.now(),
    )
    Donation.objects.create(
        series=series, email="p@example.com", amount_ugx=99_000, provider="manual"
    )
    sponsorship(series, tiers[1], "Kivu Cloud", events=[event])
    return series, event


def test_impact_series_report_totals(client, busy_series, approver):
    series, event = busy_series
    client.force_login(approver)
    html = client.get(reverse("archive_manage:impact_series", args=[series.slug])).content.decode()
    from archive.impact import series_report

    r = series_report(series)
    assert (r.page_views, r.rsvps, r.tickets_sold, r.check_ins) == (12, 2, 3, 2)
    assert (r.ticket_revenue_ugx, r.donations_count, r.donations_ugx) == (120_000, 1, 20_000)
    assert [s.sponsor.name for s in r.sponsors] == ["Kivu Cloud"]
    assert "UGX 120,000" in html and "Kivu Cloud" in html and "a@example.com" not in html


def test_impact_event_report(client, busy_series, super_admin):
    _, event = busy_series
    client.force_login(super_admin)
    response = client.get(reverse("archive_manage:impact_event", args=[event.slug]))
    assert response.status_code == 200 and "Tickets sold" in response.content.decode()


@pytest.mark.parametrize("fixture", ["organiser", "treasurer", "student"])
def test_impact_admins_only(client, request, busy_series, fixture):
    series, event = busy_series
    client.force_login(request.getfixturevalue(fixture))
    assert client.get(reverse("archive_manage:impact_index")).status_code == 403
    assert (
        client.get(reverse("archive_manage:impact_series", args=[series.slug])).status_code == 403
    )
    assert client.get(reverse("archive_manage:impact_event", args=[event.slug])).status_code == 403


# --- search ------------------------------------------------------------------------------------


def test_search_across_events_projects_and_sponsors(
    client, organiser, career_week, tiers  # noqa: F811
):
    make_event(organiser, title="Kivu cloud workshop")
    make_event(organiser, title="Kivu secret draft", status="draft")
    fair = career_week.fair_event
    Project.objects.create(
        event=fair,
        title="Kivu Farm App",
        team_name="Agri",
        programme="BSc CS",
        summary="x",
        members="A",
        status=Project.Status.ACCEPTED,
    )
    Project.objects.create(
        event=fair,
        title="Kivu Hidden",
        team_name="H",
        programme="BSc CS",
        summary="x",
        members="A",
        status=Project.Status.SUBMITTED,
    )
    sponsorship(career_week, tiers[1], "Kivu Cloud Ltd")
    r = search("  kivu  ")
    assert [e.title for e in r.events] == ["Kivu cloud workshop"]
    assert [p.title for p in r.projects] == ["Kivu Farm App"]
    assert [s.name for s, _ in r.sponsors] == ["Kivu Cloud Ltd"]
    assert search("kivu workshop").total == 1  # every word must match
    assert search("k").total == 0
    html = client.get(reverse("core:search"), {"q": "kivu"}).content.decode()
    assert "3 results" in html and "Kivu secret draft" not in html
