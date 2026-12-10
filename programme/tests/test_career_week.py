"""CW-01, CW-03..CW-07, CW-10 pages."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from django.urls import reverse
from freezegun import freeze_time

from core.models import SiteSettings
from events.models import EventSeries
from programme.models import AwardCategory, Nominee, PitchSlot, Project
from programme.tests.conftest import DINNER_END, EAT, FAIR_START
from sponsors.models import Exhibitor

pytestmark = pytest.mark.django_db
BEFORE = datetime(2027, 2, 1, 12, tzinfo=EAT)


def page(client, name, series, **query):
    url = reverse(f"programme:{name}", args=[series.slug])
    if query:
        url += "?" + "&".join(f"{k}={v}" for k, v in query.items())
    with freeze_time(BEFORE):
        response = client.get(url)
    assert response.status_code == 200, response.status_code
    return response.content.decode()


def make_project(
    series, title, programme="BSc Computer Science", status=Project.Status.ACCEPTED, **kw
):
    return Project.objects.create(
        event=series.fair_event,
        title=title,
        team_name=f"Team {title}",
        members="A\nB",
        programme=programme,
        summary="Summary",
        status=status,
        **kw,
    )


def test_series_page_timeline_and_progress(client, career_week, bars_on):
    html = page(client, "series", career_week)
    assert html.index("Career Fair") < html.index("Finalists&#x27; Dinner")
    assert "Thu 18 Mar" in html and "Sat 20 Mar" in html
    assert reverse("programme:fair", args=[career_week.slug]) in html
    assert reverse("programme:dinner", args=[career_week.slug]) in html
    # Targets come from the events: 25,690,500 + 16,100,000 and 28,000,000.
    assert "UGX 41,790,500" in html
    assert "UGX 28,000,000" in html
    assert 'role="progressbar"' in html


def test_progress_bars_are_hidden_by_default(client, career_week):
    html = page(client, "series", career_week)
    assert 'role="progressbar"' not in html and "Sponsorship raised" not in html
    home = client.get(reverse("core:home")).content.decode()
    assert "Sponsorship raised" not in home and "Student contributions" not in home


def test_progress_bars_can_be_hidden(client, career_week, bars_on):
    s = SiteSettings.load()
    s.show_sponsorship_bar = False
    s.save()
    html = page(client, "series", career_week)
    assert "UGX 41,790,500" not in html and "UGX 28,000,000" in html
    s.show_contribution_bar = False
    s.save()
    html = page(client, "series", career_week)
    assert 'role="progressbar"' not in html


@pytest.mark.parametrize("name", ["series", "fair", "dinner", "get_involved", "exhibitors"])
def test_shared_subnav_and_action_bar_on_every_series_page(client, career_week, name):
    from ticketing.tests.factories import connect

    connect(career_week.dinner_event)  # the ticketing partner sells the Dinner
    html = page(client, name, career_week)
    for label in ("Overview", "Career Fair", "Dinner &amp; Awards", "Partners", "Get involved"):
        assert f">{label}</a>" in html
    for label in ("Buy ticket", "Donate", "Exhibit"):
        assert f">{label}</a>" in html
    assert ">Sponsor</a>" not in html  # no sponsor action on the public site (PLAN.md)
    # Buy ticket goes to the partner's module on the Dinner page; Donate to the form.
    assert reverse("programme:dinner", args=[career_week.slug]) + "#tickets" in html
    assert reverse("programme:donate", args=[career_week.slug]) in html


def test_buy_ticket_hidden_until_the_partner_is_connected(client, career_week):
    html = page(client, "series", career_week)
    assert ">Buy ticket</a>" not in html and ">Donate</a>" in html


def test_action_bar_needs_no_login(client, career_week):
    html = page(client, "get_involved", career_week)
    for anchor in ("#donate", "#exhibit"):
        assert f'id="{anchor[1:]}"' in html


def test_fair_shows_only_accepted_projects_and_filters_by_programme(client, career_week):
    make_project(career_week, "Alpha", programme="BSc Computer Science")
    make_project(career_week, "Beta", programme="BSc Software Engineering")
    make_project(career_week, "Gamma", status=Project.Status.SUBMITTED)
    make_project(career_week, "Delta", status=Project.Status.REJECTED)
    html = page(client, "fair", career_week)
    assert "Alpha" in html and "Beta" in html
    assert "Gamma" not in html and "Delta" not in html
    html = page(client, "fair", career_week, programme="BSc+Software+Engineering")
    assert "Beta" in html and ">Alpha<" not in html


def test_fair_pitching_schedule_and_exhibitor_teaser(client, career_week):
    project = make_project(career_week, "Alpha")
    PitchSlot.objects.create(
        event=career_week.fair_event,
        starts_at=FAIR_START + timedelta(hours=5),
        room="Main hall",
        project=project,
    )
    Exhibitor.objects.create(
        event=career_week.fair_event, company_name="Acme Sample Ltd", booth="A1"
    )
    html = page(client, "fair", career_week)
    assert "14:00" in html and "Main hall" in html
    assert "Acme Sample Ltd" in html and "All 1 exhibitors" in html


def test_exhibitor_search(client, career_week):
    Exhibitor.objects.create(
        event=career_week.fair_event,
        company_name="Acme Sample Ltd",
        booth="A1",
        roles_offered="Data analyst intern",
    )
    Exhibitor.objects.create(
        event=career_week.fair_event, company_name="Other Co", booth="B2", roles_offered="Sales"
    )
    html = page(client, "exhibitors", career_week, q="data")
    assert "Acme Sample Ltd" in html and "Other Co" not in html
    html = page(client, "exhibitors", career_week, q="b2")
    assert "Other Co" in html and "Acme Sample Ltd" not in html
    html = page(client, "exhibitors", career_week)
    assert "Data analyst intern" in html


def test_dinner_nominees_and_winners(client, career_week):
    project = make_project(career_week, "Alpha")
    hidden = AwardCategory.objects.create(
        event=career_week.dinner_event, name="Hidden Category", order=2
    )
    Nominee.objects.create(category=hidden, name="Secret Nominee")
    shown = AwardCategory.objects.create(
        event=career_week.dinner_event, name="Best Project", order=1, nominees_published=True
    )
    Nominee.objects.create(category=shown, name="Team Alpha", project=project)
    html = page(client, "dinner", career_week)
    assert "Best Project" in html and "Hidden Category" in html
    assert "Team Alpha" in html and "Secret Nominee" not in html
    assert "Pitched at the Career Fair" in html and project.get_absolute_url() in html
    assert "Winner" not in html

    Nominee.objects.filter(name="Secret Nominee").update(is_winner=True)
    html = page(client, "dinner", career_week)
    assert "Secret Nominee" in html and "Winner" in html


def test_recap_mode_after_the_week(client, career_week):
    project = make_project(career_week, "Alpha")
    cat = AwardCategory.objects.create(
        event=career_week.dinner_event, name="Best Project", nominees_published=True
    )
    Nominee.objects.create(category=cat, name="Team Alpha", project=project, is_winner=True)
    from ticketing.tests.factories import connect

    connect(career_week.dinner_event)
    url = reverse("programme:series", args=[career_week.slug])
    with freeze_time(DINNER_END - timedelta(minutes=1)):
        html = client.get(url).content.decode()
    assert "See you next year" not in html and ">Buy ticket</a>" in html
    with freeze_time(DINNER_END + timedelta(minutes=1)):
        html = client.get(url).content.decode()
    assert "See you next year" in html
    assert "Winners" in html and "Team Alpha" in html
    assert "Thank you to our partners" in html
    assert ">Buy ticket</a>" not in html and 'role="progressbar"' not in html


def test_series_pages_have_open_graph(client, career_week):
    html = page(client, "series", career_week)
    assert '<meta property="og:title" content="CoCIS Career Week 2027">' in html
    assert "https://wa.me/?text=" in html


def test_non_career_week_series_uses_generic_page(client, organiser):
    series = EventSeries.objects.create(name="Guild Week", slug="guild-week", year=2027)
    response = client.get(reverse("programme:series", args=["guild-week"]))
    assert response.status_code == 200 and "Guild Week" in response.content.decode()
    assert client.get(reverse("programme:fair", args=["guild-week"])).status_code == 404
    del series


def test_unknown_series_is_404(client, db):
    assert client.get("/no-such-series/").status_code == 404


def test_reserved_slug_rejected(db):
    from django.core.exceptions import ValidationError

    with pytest.raises(ValidationError):
        EventSeries(name="Events", slug="events", year=2027).full_clean()


def test_dinner_page_puts_the_instalments_flyer_with_the_tickets(
    client, career_week, settings, tmp_path
):
    from django.core.files.base import ContentFile

    from core.tests.test_local_photos import jpeg
    from events.models import Flyer

    settings.MEDIA_ROOT = str(tmp_path)
    dinner = career_week.dinner_event
    for order, label in ((1, "Tickets"), (2, "Installments")):
        Flyer.objects.create(
            event=dinner, image=ContentFile(jpeg(), name=f"{label}.jpg"),
            alt_text=f"{label} flyer text", label=label, order=order,
        )  # fmt: skip
    page = client.get(reverse("programme:dinner", args=[career_week.slug])).content.decode()
    tickets = page.index('id="tickets"')
    assert page.index('alt="Tickets flyer text"') < tickets  # the poster in the hero
    assert page.index('alt="Installments flyer text"') > tickets
    assert "Pay in instalments" in page
    assert "gala" not in page  # the old oxblood-and-gold styling is gone
