"""Object-level rules for events. Deny by default; each function is tested directly."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from django.shortcuts import get_object_or_404

from accounts.roles import Role, has_role, is_super_admin

from .models import Event

EDITABLE_STATUSES = {Event.Status.DRAFT, Event.Status.REJECTED, Event.Status.PUBLISHED}
SUBMITTABLE_STATUSES = {Event.Status.DRAFT, Event.Status.REJECTED}


def _active(user: Any) -> bool:
    return bool(getattr(user, "is_authenticated", False) and user.is_active)


def is_event_organiser(user: Any, event: Event) -> bool:
    """Owner or co-organiser who still holds the Organiser role, or a Super-admin (user decision
    2026-12-09: the Super-admin can edit all content on the site)."""
    if not _active(user):
        return False
    if is_super_admin(user):
        return True
    if not has_role(user, Role.ORGANISER):
        return False
    return event.owner_id == user.pk or event.co_organisers.filter(pk=user.pk).exists()


def can_create_event(user: Any, **_: Any) -> bool:
    return _active(user) and (has_role(user, Role.ORGANISER) or is_super_admin(user))


def can_edit_event(user: Any, event: Event) -> bool:
    """Drafts and rejected events, and published events (decision 2026-12-08: published
    edits go live immediately and are audited with old and new values). Pending events are
    withdrawn first; cancelled events are final."""
    return event.status in EDITABLE_STATUSES and is_event_organiser(user, event)


def can_submit_event(user: Any, event: Event) -> bool:
    return event.status in SUBMITTABLE_STATUSES and is_event_organiser(user, event)


def can_withdraw_event(user: Any, event: Event) -> bool:
    return event.status == Event.Status.PENDING and is_event_organiser(user, event)


def can_approve_events(user: Any, **_: Any) -> bool:
    """Approvers publish (spec §4), and the Super-admin (user decision 2026-12-09)."""
    return _active(user) and (has_role(user, Role.APPROVER) or is_super_admin(user))


def can_cancel_event(user: Any, event: Event) -> bool:
    if event.status == Event.Status.CANCELLED:
        return False
    return is_event_organiser(user, event) or can_approve_events(user)


def can_preview_event(user: Any, event: Event) -> bool:
    """See an event that is not public yet."""
    if is_event_organiser(user, event):
        return True
    return can_approve_events(user) and event.status != Event.Status.DRAFT


def can_view_event(user: Any, event: Event) -> bool:
    return event.is_public or can_preview_event(user, event)


def can_view_attendees(user: Any, event: Event) -> bool:
    """Personal data: the event's organisers, the Treasurer and Super-admins only (NFR-04)."""
    if not _active(user):
        return False
    return is_event_organiser(user, event) or has_role(user, Role.TREASURER) or is_super_admin(user)


def event_check(rule: Callable[[Any, Event], bool]) -> Callable[..., bool]:
    """Adapt rule(user, event) to core.permissions.require, which passes URL kwargs."""

    def check(user: Any, slug: str, **_: Any) -> bool:
        return rule(user, get_object_or_404(Event, slug=slug))

    check.__name__ = f"event_check_{rule.__name__}"
    return check
