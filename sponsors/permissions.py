from __future__ import annotations

from typing import Any

from accounts.roles import Role, has_role


def can_manage_sponsorships(user: Any, **_: Any) -> bool:
    """Sponsorship money and sponsor contact details: the Treasurer only (spec §8)."""
    return bool(user.is_authenticated and user.is_active and has_role(user, Role.TREASURER))
