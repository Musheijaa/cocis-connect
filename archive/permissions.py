from __future__ import annotations

from typing import Any

from accounts.roles import Role, has_role, is_super_admin


def can_view_impact(user: Any) -> bool:
    """FR-15 "admins only": the Super-admin and Approvers (lecturers / College admin).
    Default recorded in PLAN.md 2026-12-08; reports hold totals only, no personal data."""
    if not (getattr(user, "is_authenticated", False) and user.is_active):
        return False
    return is_super_admin(user) or has_role(user, Role.APPROVER)
