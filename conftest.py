"""Shared pytest fixtures: one user per role."""

from __future__ import annotations

import pytest
from django.contrib.auth.models import Group

from accounts.models import User
from accounts.roles import Role


def make_user(email: str, *roles: Role, **extra) -> User:
    user = User.objects.create_user(
        email=email, password="pw-test-123", full_name=email.split("@")[0], **extra
    )
    if roles:
        user.groups.set([Group.objects.get(name=r.value) for r in roles])
    return user


@pytest.fixture
def student(db) -> User:
    return make_user("student@test.ug")


@pytest.fixture
def organiser(db) -> User:
    return make_user("organiser@test.ug", Role.ORGANISER)


@pytest.fixture
def other_organiser(db) -> User:
    return make_user("organiser2@test.ug", Role.ORGANISER)


@pytest.fixture
def treasurer(db) -> User:
    return make_user("treasurer@test.ug", Role.TREASURER)


@pytest.fixture
def approver(db) -> User:
    return make_user("approver@test.ug", Role.APPROVER)


@pytest.fixture
def super_admin(db) -> User:
    return User.objects.create_superuser(
        email="admin@test.ug", password="pw-test-123", full_name="Admin"
    )


# Shared Career Week fixture (series with Fair and Dinner), used across apps.
from programme.tests.conftest import career_week  # noqa: E402,F401


@pytest.fixture
def bars_on(db):
    """The public progress bars are off by default (user decision); tests of the bars turn them on."""
    from core.models import SiteSettings

    s = SiteSettings.load()
    s.show_sponsorship_bar = s.show_contribution_bar = True
    s.save()
    return s
