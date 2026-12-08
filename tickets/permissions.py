from __future__ import annotations

from typing import Any

from accounts.roles import Role, has_role
from events.models import Event
from events.permissions import is_event_organiser


def can_check_in(user: Any, event: Event) -> bool:
    """The event's organisers and the Treasurer (who has Organiser rights) check people in."""
    if not (getattr(user, "is_authenticated", False) and user.is_active):
        return False
    return is_event_organiser(user, event) or has_role(user, Role.TREASURER)
