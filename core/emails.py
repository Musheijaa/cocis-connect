"""Queue emails in the outbox and deliver them with retry (NFR-06).

Use queue_email() everywhere. It renders `<template>.txt` (and `<template>.html` if it exists),
stores the message, and tries to send it once the current transaction commits. If that
fails, `manage.py send_outbox` (cron, every 15 minutes) retries with backoff.
"""

from __future__ import annotations

import base64
import logging
from datetime import datetime, timedelta
from typing import Any

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.db.models import Q, QuerySet
from django.template import TemplateDoesNotExist
from django.template.loader import render_to_string
from django.utils import timezone

from .models import EmailOutbox, SiteSettings

logger = logging.getLogger(__name__)


def queue_email(
    to: list[str] | str,
    subject: str,
    template: str,
    context: dict[str, Any] | None = None,
    attachments: list[tuple[str, bytes, str]] | None = None,
    *,
    send_now: bool = True,
    send_after: datetime | None = None,
) -> EmailOutbox:
    recipients = [to] if isinstance(to, str) else list(to)
    ctx = {
        "site_settings": SiteSettings.load(),
        "site_url": settings.SITE_URL,
        "admin_url": settings.ADMIN_SITE_URL or settings.SITE_URL,
        **(context or {}),
    }
    body_text = render_to_string(f"{template}.txt", ctx)
    try:
        body_html = render_to_string(f"{template}.html", ctx)
    except TemplateDoesNotExist:
        body_html = ""
    return queue_raw(
        recipients,
        subject,
        body_text,
        body_html,
        attachments=attachments,
        send_now=send_now,
        send_after=send_after,
    )


def queue_raw(
    to: list[str] | str,
    subject: str,
    body_text: str,
    body_html: str = "",
    *,
    attachments: list[tuple[str, bytes, str]] | None = None,
    send_now: bool = True,
    send_after: datetime | None = None,
) -> EmailOutbox:
    """Queue an already-rendered email. With send_after, it waits in the outbox until then
    (send_outbox picks it up); used for reminder quiet hours."""
    message = EmailOutbox.objects.create(
        to=[to] if isinstance(to, str) else list(to),
        subject=subject,
        body_text=body_text,
        body_html=body_html,
        attachments=[
            {
                "filename": name,
                "mimetype": mimetype,
                "content_b64": base64.b64encode(content).decode("ascii"),
            }
            for name, content, mimetype in (attachments or [])
        ],
        next_attempt_at=send_after,
    )
    if send_now and send_after is None:
        transaction.on_commit(lambda: deliver(message.pk))
    return message


def deliver(message_id: int) -> bool:
    """Try to send one queued email. Returns True if it is (now or already) sent."""
    if not settings.EMAIL_ENABLED:
        return False  # waits in the outbox; not counted as a failed attempt
    with transaction.atomic():
        message = EmailOutbox.objects.select_for_update().filter(pk=message_id).first()
        if message is None or message.sent_at is not None:
            return message is not None
        email = EmailMultiAlternatives(
            subject=message.subject,
            body=message.body_text,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=message.to,
        )
        if message.body_html:
            email.attach_alternative(message.body_html, "text/html")
        for item in message.attachments:
            email.attach(item["filename"], base64.b64decode(item["content_b64"]), item["mimetype"])
        message.attempts += 1
        try:
            email.send(fail_silently=False)
        except Exception as exc:  # noqa: BLE001 - any SMTP/network failure is retried
            logger.warning("Email %s failed (attempt %s): %s", message.pk, message.attempts, exc)
            message.last_error = str(exc)[:2000]
            backoff_minutes = 2 ** min(message.attempts, 8)
            message.next_attempt_at = timezone.now() + timedelta(minutes=backoff_minutes)
            message.save(update_fields=["attempts", "last_error", "next_attempt_at", "updated_at"])
            return False
        message.sent_at = timezone.now()
        message.last_error = ""
        message.save(update_fields=["attempts", "sent_at", "last_error", "updated_at"])
        return True


def pending_messages() -> QuerySet[EmailOutbox]:
    """Unsent emails that are due for a (re)try."""
    now = timezone.now()
    return EmailOutbox.objects.filter(
        Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=now),
        sent_at__isnull=True,
        attempts__lt=settings.EMAIL_OUTBOX_MAX_ATTEMPTS,
    ).order_by("created_at")
