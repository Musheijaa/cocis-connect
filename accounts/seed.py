"""Development users: the Super-admin and one Organiser, who owns the sample events (user
decisions 2026-12-09 and 2026-12-12, when the Treasurer role was retired). Password: changeme.
Never run in production."""

from __future__ import annotations

from django.contrib.auth.models import Group

from .models import User
from .roles import Role

DEV_PASSWORD = "changeme"

SEED_USERS: list[dict] = [
    {"email": "superadmin@example.com", "full_name": "Sam Admin (sample)", "super": True},
    {
        "email": "organiser@example.com",
        "full_name": "Olive Organiser (sample)",
        "roles": [Role.ORGANISER],
    },
]


def seed_users(stdout=None) -> list[User]:
    users = []
    for spec in SEED_USERS:
        user, created = User.objects.get_or_create(
            email=spec["email"], defaults={"full_name": spec["full_name"]}
        )
        user.full_name = spec["full_name"]
        user.reg_number = spec.get("reg_number", "")
        user.programme = spec.get("programme", "")
        user.year = spec.get("year")
        user.is_superuser = user.is_staff = spec.get("super", False)
        if created:
            user.set_password(DEV_PASSWORD)
        user.save()
        groups = [Group.objects.get(name=r.value) for r in spec.get("roles", [])]
        user.groups.set(groups)
        users.append(user)
        if stdout:
            stdout.write(f"  user {user.email} ({'created' if created else 'updated'})")
    return users
