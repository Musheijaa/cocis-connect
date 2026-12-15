"""robots.txt, sitemap.xml, canonical link and structured data for search engines."""

from __future__ import annotations

import json
import re

import pytest

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def site(settings):
    settings.SITE_URL = "https://example.org"
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}}


def test_robots_points_to_sitemap_and_hides_private_areas(client):
    r = client.get("/robots.txt")
    assert r.status_code == 200 and r["Content-Type"].startswith("text/plain")
    text = r.content.decode()
    assert "Sitemap: https://example.org/sitemap.xml" in text
    assert "Disallow: /manage/" in text and "Disallow: /accounts/" in text


def test_sitemap_lists_published_events_only(client, organiser):
    from datetime import timedelta

    from django.utils import timezone

    from events.models import Event

    start = timezone.now() + timedelta(days=3)
    common = dict(starts_at=start, ends_at=start + timedelta(hours=2), owner=organiser)
    Event.objects.create(title="Open day", status=Event.Status.PUBLISHED, **common)
    Event.objects.create(title="Secret draft", status=Event.Status.DRAFT, **common)
    r = client.get("/sitemap.xml")
    assert r.status_code == 200
    body = r.content.decode()
    assert "<loc>https://example.org/</loc>" in body
    assert "https://example.org/events/open-day/" in body
    assert "secret-draft" not in body


def test_pages_have_canonical_on_public_address(client):
    body = client.get("/events/").content.decode()
    assert '<link rel="canonical" href="https://example.org/events/">' in body


def test_home_has_website_structured_data(client):
    body = client.get("/").content.decode()
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', body)
    assert m
    data = json.loads(m.group(1))
    site = data["@graph"][0]
    assert site["@type"] == "WebSite" and site["url"] == "https://example.org/"
    assert "CoCIS Connect" in [site["name"], *site["alternateName"]]
