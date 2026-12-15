"""www.<public host> redirects permanently to the public address."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.django_db


@pytest.fixture
def public(settings):
    settings.SITE_URL = "https://example.org"
    settings.ALLOWED_HOSTS = ["example.org", "www.example.org"]


def test_www_redirects_to_public_address_keeping_the_path(client, public):
    r = client.get("/events/some-event/?a=1", HTTP_HOST="www.example.org")
    assert r.status_code == 301
    assert r["Location"] == "https://example.org/events/some-event/?a=1"


def test_public_address_is_served(client, public):
    assert client.get("/", HTTP_HOST="example.org").status_code == 200


def test_no_redirect_when_site_url_is_itself_www(client, settings):
    settings.SITE_URL = "https://www.example.org"
    settings.ALLOWED_HOSTS = ["www.example.org"]
    assert client.get("/", HTTP_HOST="www.example.org").status_code == 200
