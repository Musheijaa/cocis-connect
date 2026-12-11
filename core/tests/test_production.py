"""Running in production: the email switch and the health check (Railway, Dec 2026)."""

import io

import pytest
from django.core import mail
from django.core.management import call_command

from core.emails import queue_raw
from core.models import EmailOutbox

pytestmark = pytest.mark.django_db


def test_with_email_off_mail_waits_in_the_outbox_and_goes_out_later(settings):
    settings.EMAIL_ENABLED = False
    queue_raw("someone@example.com", "Receipt", "Thank you.")
    out = io.StringIO()
    call_command("send_outbox", stdout=out)
    message = EmailOutbox.objects.get()
    assert len(mail.outbox) == 0 and message.sent_at is None and message.attempts == 0
    assert "switched off" in out.getvalue() and "1 waiting" in out.getvalue()
    settings.EMAIL_ENABLED = True
    call_command("send_outbox", stdout=io.StringIO())
    message.refresh_from_db()
    assert len(mail.outbox) == 1 and message.sent_at is not None


def test_health_check_answers_with_the_database(client):
    response = client.get("/healthz/")
    assert response.status_code == 200 and response.content == b"ok"


def test_uploads_are_served_without_a_bucket(client, settings, tmp_path):
    """Live on Railway, photos sit on a volume and the site serves them (DEBUG is off)."""
    settings.MEDIA_ROOT = tmp_path
    (tmp_path / "news").mkdir()
    (tmp_path / "news" / "photo.webp").write_bytes(b"RIFF....WEBP")
    response = client.get("/media/news/photo.webp")
    assert response.status_code == 200 and "max-age=604800" in response["Cache-Control"]
    assert b"".join(response.streaming_content) == b"RIFF....WEBP"
    for escape in ("/media/../config/settings/base.py", "/media/..%2f..%2fconfig/settings/base.py"):
        assert client.get(escape).status_code in (400, 404)
    assert client.get("/media/news/missing.webp").status_code == 404
