"""Development users, one per role. Password: changeme. Never run in production."""

from __future__ import annotations

from django.contrib.auth.models import Group

from .models import User
from .roles import Role

DEV_PASSWORD = "changeme"

SEED_USERS: list[dict] = [
    {"email": "superadmin@example.com", "full_name": "Sam Admin (sample)", "super": True},
    {
        "email": "organiser@example.com",
        "full_name": "Olivia Organiser (sample)",
        "roles": [Role.ORGANISER],
    },
    {
        "email": "organiser2@example.com",
        "full_name": "Oscar Organiser (sample)",
        "roles": [Role.ORGANISER],
    },
    {
        "email": "treasurer@example.com",
        "full_name": "Tendo Treasurer (sample)",
        "roles": [Role.TREASURER],
    },
    {
        "email": "approver@example.com",
        "full_name": "Dr Amina Approver (sample)",
        "roles": [Role.APPROVER],
    },
    {
        "email": "officer@example.com",
        "full_name": "Elijah Officer (sample)",
        "roles": [Role.ELECTION_OFFICER],
    },
    {
        "email": "student@example.com",
        "full_name": "Sarah Student (sample)",
        "reg_number": "23/U/0001",
        "programme": "BSc Computer Science",
        "year": 4,
    },
    {
        "email": "candidate@example.com",
        "full_name": "Calvin Candidate (sample)",
        "reg_number": "23/U/0002",
        "programme": "BSc Software Engineering",
        "year": 3,
        "candidate": True,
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
        user.is_candidate = spec.get("candidate", False)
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
