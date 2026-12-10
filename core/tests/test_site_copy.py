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
    assert Question.objects.filter(series=series).count() == 6
    assert Question.objects.filter(series__isnull=True).count() == 4
    assert Announcement.objects.count() == 3  # the debate notice needs its event


def test_about_page_shows_story_and_questions(client):
    site = SiteSettings.load()
    site.about = "First paragraph.\n\nSecond paragraph."
    site.save()
    Question.objects.create(question="Do I need an account?", answer="No.")
    html = client.get(reverse("core:about")).content.decode()
    assert "Second paragraph." in html and "Do I need an account?" in html
    home = client.get(reverse("core:home")).content.decode()
    assert "First paragraph." in home and "Second paragraph." not in home
