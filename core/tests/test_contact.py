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
