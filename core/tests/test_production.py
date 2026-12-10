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
