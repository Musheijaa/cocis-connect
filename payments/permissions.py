from __future__ import annotations

from typing import Any

from accounts.roles import Role, has_role


def is_treasurer(user: Any, **_: Any) -> bool:
    """All payments, donations and contribution targets: the Treasurer (spec §4)."""
    return bool(user.is_authenticated and user.is_active and has_role(user, Role.TREASURER))
