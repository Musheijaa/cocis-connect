import io

import pytest
from django.core.management import call_command
from django.urls import reverse

from core.models import Question, SiteSettings
from events.models import Announcement, EventSeries
from events.tests.factories import make_event

pytestmark = pytest.mark.django_db


def test_load_site_copy_fills_pages_and_is_idempotent(organiser):
    series = EventSeries.objects.create(
        name="CoCIS Career Week 2027", slug="career-week-2027", year=2027
    )
    make_event(owner=organiser, slug="career-fair-2027", series=series)
    call_command("load_site_copy", stdout=io.StringIO())
    call_command("load_site_copy", stdout=io.StringIO())
    assert SiteSettings.load().about.startswith("CoCIS Connect is")
    series.refresh_from_db()
    assert "Career Week" in series.about
    assert Question.objects.filter(series=series).count() == 5
    assert Question.objects.filter(series__isnull=True).count() == 4
    # Only the notices whose event exists: the Fair's four (the Dinner, Symposium and debate
    # notices need their events).
    assert Announcement.objects.count() == 4


def test_home_news_shows_up_to_seven_notices_and_no_elections(client, organiser):
    from django.utils import timezone

    fair = make_event(owner=organiser, slug="fair")
    vote = make_event(owner=organiser, slug="vote", type="elections")
    for n in range(9):
        Announcement.objects.create(
            event=fair, title=f"Notice {n}", body="Body", pinned=True, published_at=timezone.now()
        )
    Announcement.objects.create(
        event=vote, title="Debate notice", body="Body", pinned=True, published_at=timezone.now()
    )
    html = client.get(reverse("core:home")).content.decode()
    assert sum(f"Notice {n}<" in html for n in range(9)) == 7
    assert "Debate notice" not in html and "news-lead" in html


def test_about_page_shows_story_and_questions(client):
    site = SiteSettings.load()
    site.about = "First paragraph.\n\nSecond paragraph."
    site.save()
    Question.objects.create(question="Do I need an account?", answer="No.")
    html = client.get(reverse("core:about")).content.decode()
    assert "Second paragraph." in html and "Do I need an account?" in html
    for gone in ("Who it's for", "How it works", "Programmes at CoCIS", "Get in touch"):
        assert gone not in html
    home = client.get(reverse("core:home")).content.decode()
    assert "First paragraph." not in home  # the About band left the home page (user, 10 Dec)


def test_about_banner_photo(client):
    from events.tests.test_images import jpeg

    assert "photo-hero" not in client.get(reverse("core:about")).content.decode()
    site = SiteSettings.load()
    site.about_hero_image = jpeg(1600, 900)
    site.about_hero_image_alt = "Students outside the college"
    site.save()
    assert "photo-hero" in client.get(reverse("core:about")).content.decode()


def test_load_site_copy_retires_the_old_ticket_faqs(organiser):
    """Tickets moved to the ticketing partner (PLAN 10 Dec): old FAQs go, edited ones stay."""
    from core.management.commands.load_site_copy import REWORDED

    old = Question.objects.create(question="I bought a ticket. Where is it?", answer="QR code")
    question, old_answer, new_answer = REWORDED[0]
    stale = Question.objects.create(question=question, answer=old_answer)
    mine = Question.objects.create(question=REWORDED[1][0], answer="Our own words.")
    call_command("load_site_copy", stdout=io.StringIO())
    assert not Question.objects.filter(pk=old.pk).exists()
    stale.refresh_from_db()
    mine.refresh_from_db()
    assert stale.answer == new_answer and "donate" not in stale.answer
    assert mine.answer == "Our own words."  # a committee's edit is kept


def test_load_site_copy_removes_donation_wording(organiser):
    """Donations were removed (PLAN 12 Dec): old answers and the donation notice go."""
    from core.management.commands.load_site_copy import REWORDED
    from events.models import Announcement
    from events.tests.factories import make_event

    event = make_event(organiser, slug="finalists-dinner-2027")
    Announcement.objects.create(event=event, title="Support the Class of 2027", body="Donate")
    for question, old_answer, _ in REWORDED[2:]:
        Question.objects.create(question=question, answer=old_answer)
    call_command("load_site_copy", stdout=io.StringIO())
    assert not Announcement.objects.filter(title="Support the Class of 2027").exists()
    assert not Question.objects.filter(answer__icontains="donate").exists()
