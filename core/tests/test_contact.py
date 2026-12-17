"""Contact us page, the nav, and the social accounts shown there."""

from __future__ import annotations

import pytest

from core.models import ContactMessage, EmailOutbox, SiteSettings

pytestmark = pytest.mark.django_db

GOOD = {
    "name": "Amina K",
    "email": "amina@example.com",
    "subject": "Tickets",
    "message": "When do Dinner tickets go on sale?",
    "consent": "on",
}


def test_message_is_kept_and_emailed_to_the_committee(client):
    r = client.post("/contact/", GOOD)
    assert r.status_code == 302 and r["Location"] == "/contact/"
    msg = ContactMessage.objects.get()
    assert msg.subject == "Tickets" and not msg.handled
    mail = EmailOutbox.objects.get()
    assert "Website message: Tickets" in mail.subject
    assert "amina@example.com" in mail.body_text


@pytest.mark.parametrize("change", [{"consent": ""}, {"website": "spam.example"}, {"email": "x"}])
def test_message_needs_consent_a_real_email_and_no_bot(client, change):
    r = client.post("/contact/", {**GOOD, **change})
    assert r.status_code == 200
    assert not ContactMessage.objects.exists()


def test_contact_page_shows_details_and_social_handles(client):
    s = SiteSettings.load()
    s.contact_email = "team@example.org"
    s.x_url = "https://x.com/CgcMakCoCIS"
    s.tiktok_url = "https://www.tiktok.com/@cocis.dinner"
    s.instagram_url = "https://www.instagram.com/cocisdinner/"
    s.save()
    body = client.get("/contact/").content.decode()
    assert "team@example.org" in body
    for handle in ("@CgcMakCoCIS", "@cocis.dinner", "@cocisdinner"):
        assert handle in body


def test_nav_has_contact_us_after_partners_and_no_football(client):
    body = client.get("/").content.decode()
    nav = body[body.index('aria-label="Main"') :]
    nav = nav[: nav.index("</nav>")]
    assert nav.index(">Partners<") < nav.index(">Contact us<")
    assert ">Football<" not in nav


def test_social_icons_use_each_apps_colours(client):
    s = SiteSettings.load()
    s.x_url = "https://x.com/a"
    s.instagram_url = "https://www.instagram.com/b/"
    s.save()
    body = client.get("/contact/").content.decode()
    assert "social-x" in body and "social-instagram" in body


def test_about_keeps_the_questions_without_mission_or_quick_links(client):
    body = client.get("/about/").content.decode()
    assert "Our mission" not in body and "What you'll find here" not in body
    assert "Still have a question?" in body
