"""The event approval flow (FR-17): draft → pending → published | rejected, plus cancel.

Every transition is audited and emails the event's organisers. Views call these functions;
they raise TransitionError when the move isn't allowed.
"""

from __future__ import annotations

from typing import Any

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from accounts.roles import Role
from core.audit import audit
from core.emails import queue_email

from . import permissions as perms
from .models import Event

S = Event.Status


class TransitionError(Exception):
    pass


def _organiser_emails(event: Event) -> list[str]:
    return sorted({u.email for u in event.organisers if u.is_active})


def _approver_emails() -> list[str]:
    User = get_user_model()
    return sorted(
        User.objects.filter(groups__name=Role.APPROVER.value, is_active=True)
        .values_list("email", flat=True)
        .distinct()
    )


def _set_status(event: Event, user: Any, new_status: str, **fields: Any) -> None:
    old_status = event.status
    event.status = new_status
    for name, value in fields.items():
        setattr(event, name, value)
    event.save(update_fields=["status", "updated_at", *fields.keys()])
    audit(
        user,
        f"event.{new_status}",
        event,
        changes={"status": [old_status, new_status], **{k: str(v) for k, v in fields.items()}},
    )


def _notify_organisers(event: Event, subject: str, actor: Any) -> None:
    recipients = _organiser_emails(event)
    if recipients:
        queue_email(
            recipients,
            subject,
            "events/emails/status_changed",
            {"event": event, "actor": actor},
        )


@transaction.atomic
def submit(event: Event, user: Any) -> None:
    if not perms.can_submit_event(user, event):
        raise TransitionError("Only the event's organisers can submit a draft or rejected event.")
    _set_status(event, user, S.PENDING)
    _notify_organisers(event, f"Submitted for approval: {event.title}", user)
    approvers = _approver_emails()
    if approvers:
        queue_email(
            approvers,
            f"Event waiting for approval: {event.title}",
            "events/emails/needs_approval",
            {"event": event, "actor": user},
        )


@transaction.atomic
def withdraw(event: Event, user: Any) -> None:
    if not perms.can_withdraw_event(user, event):
        raise TransitionError("Only a pending event can be withdrawn, by its organisers.")
    _set_status(event, user, S.DRAFT)
    _notify_organisers(event, f"Back to draft: {event.title}", user)


@transaction.atomic
def approve(event: Event, user: Any) -> None:
    if not perms.can_approve_events(user):
        raise TransitionError("Only Approvers can publish events.")
    if event.status != S.PENDING:
        raise TransitionError("Only events waiting for approval can be published.")
    _set_status(
        event,
        user,
        S.PUBLISHED,
        approved_by=user,
        published_at=timezone.now(),
        rejection_reason="",
    )
    _notify_organisers(event, f"Published: {event.title}", user)


@transaction.atomic
def reject(event: Event, user: Any, reason: str) -> None:
    if not perms.can_approve_events(user):
        raise TransitionError("Only Approvers can reject events.")
    if event.status != S.PENDING:
        raise TransitionError("Only events waiting for approval can be rejected.")
    reason = (reason or "").strip()
    if not reason:
        raise TransitionError("Give a reason so the organisers know what to change.")
    _set_status(event, user, S.REJECTED, rejection_reason=reason)
    _notify_organisers(event, f"Changes needed: {event.title}", user)


@transaction.atomic
def cancel(event: Event, user: Any, reason: str = "") -> None:
    if not perms.can_cancel_event(user, event):
        raise TransitionError("You can't cancel this event.")
    _set_status(event, user, S.CANCELLED, cancellation_reason=(reason or "").strip())
    _notify_organisers(event, f"Cancelled: {event.title}", user)
