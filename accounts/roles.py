"""Roles are Django groups. Object-level rules live in each app's permissions.py.

Visitor = anonymous. Student = any signed-in user. Super-admin = is_superuser.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any


class Role(StrEnum):
    ORGANISER = "Organiser"
    TREASURER = "Treasurer"
    APPROVER = "Approver"
    ELECTION_OFFICER = "Election Officer"


# A Treasurer has Organiser rights (spec §4).
IMPLIED_BY: dict[Role, set[Role]] = {
    Role.ORGANISER: {Role.ORGANISER, Role.TREASURER},
    Role.TREASURER: {Role.TREASURER},
    Role.APPROVER: {Role.APPROVER},
    Role.ELECTION_OFFICER: {Role.ELECTION_OFFICER},
}

COMMITTEE_ROLES = {Role.ORGANISER, Role.TREASURER, Role.APPROVER, Role.ELECTION_OFFICER}


def role_names(user: Any) -> set[str]:
    """Group names of a user, cached on the user object for the request."""
    if not getattr(user, "is_authenticated", False) or not user.is_active:
        return set()
    cache = getattr(user, "_role_cache", None)
    if cache is None:
        cache = set(user.groups.values_list("name", flat=True))
        user._role_cache = cache
    return cache


def has_role(user: Any, role: Role) -> bool:
    """True if the user holds the role (or one that implies it). Superusers are not
    assumed to hold roles: each permission check decides whether the Super-admin passes."""
    names = role_names(user)
    return any(r.value in names for r in IMPLIED_BY[role])


def is_super_admin(user: Any) -> bool:
    return bool(getattr(user, "is_authenticated", False) and user.is_active and user.is_superuser)


def is_committee(user: Any) -> bool:
    return is_super_admin(user) or any(has_role(user, r) for r in COMMITTEE_ROLES)
