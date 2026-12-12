"""ADMIN_SITE_URL: the admin has its own address; each address redirects to the other."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.django_db
ADMIN = "admin.example.org"


@pytest.fixture
def split(settings):
    settings.SITE_URL = "https://example.org"
    settings.ADMIN_SITE_URL = f"https://{ADMIN}"
    settings.ALLOWED_HOSTS = ["example.org", ADMIN]


def test_public_address_sends_admin_pages_to_admin_address(client, split):
    r = client.get("/manage/ticketing/?q=x", HTTP_HOST="example.org")
    assert r.status_code == 302
    assert r["Location"] == f"https://{ADMIN}/manage/ticketing/?q=x"
    r = client.get("/admin/", HTTP_HOST="example.org")
    assert r["Location"] == f"https://{ADMIN}/admin/"


def test_admin_address_opens_on_overview(client, split):
    r = client.get("/", HTTP_HOST=ADMIN)
    assert r.status_code == 302 and r["Location"] == "/manage/"


def test_admin_address_sends_public_pages_to_public_site(client, split):
    r = client.get("/events/some-event/", HTTP_HOST=ADMIN)
    assert r["Location"] == "https://example.org/events/some-event/"


def test_admin_address_serves_admin_and_sign_in(client, split, organiser):
    assert client.get("/accounts/login/", HTTP_HOST=ADMIN).status_code == 200
    client.force_login(organiser)
    assert client.get("/manage/", HTTP_HOST=ADMIN).status_code == 200


def test_public_pages_unchanged_on_public_address(client, split):
    assert client.get("/", HTTP_HOST="example.org").status_code == 200


def test_off_by_default_admin_at_manage(client, organiser):
    client.force_login(organiser)
    assert client.get("/manage/").status_code == 200


def test_committee_emails_link_to_admin_address(settings, mailoutbox):
    from django.template.loader import render_to_string

    settings.ADMIN_SITE_URL = f"https://{ADMIN}"
    body = render_to_string(
        "sponsors/emails/enquiry_committee.txt",
        {"admin_url": settings.ADMIN_SITE_URL, "enquiry": None},
    )
    assert f"https://{ADMIN}/manage/sponsors/enquiries/" in body
