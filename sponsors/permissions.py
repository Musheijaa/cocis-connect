from __future__ import annotations

from typing import Any

from accounts.roles import is_super_admin


def can_manage_sponsorships(user: Any, **_: Any) -> bool:
    """Sponsors, their tiers and contact details: the Super-admin (the Treasurer role was
    retired on 2026-12-12)."""
    return is_super_admin(user)
