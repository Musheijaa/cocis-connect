from __future__ import annotations

import pytest
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.urls import reverse

from accounts.models import User
from accounts.roles import Role, has_role, is_committee, is_super_admin
from conftest import make_user
from core.models import AuditLog

pytestmark = pytest.mark.django_db


def test_role_groups_exist():
    assert set(Group.objects.values_list("name", flat=True)) >= {r.value for r in Role}


def test_email_is_normalised_to_lowercase():
    user = User.objects.create_user(email="Jane.Doe@Example.COM", password="x", full_name="Jane")
    assert user.email == "jane.doe@example.com"


def test_login_with_email_is_case_insensitive(client):
    make_user("kato@test.ug")
    response = client.post(
        reverse("accounts:login"), {"username": "KATO@test.ug", "password": "pw-test-123"}
    )
    assert response.status_code == 302
    assert client.session.get("_auth_user_id")


def test_wrong_password_is_rejected(client):
    make_user("kato@test.ug")
    response = client.post(
        reverse("accounts:login"), {"username": "kato@test.ug", "password": "no"}
    )
    assert response.status_code == 200
    assert not client.session.get("_auth_user_id")


def test_login_is_rate_limited(client):
    cache.clear()
    url = reverse("accounts:login")
    statuses = [
        client.post(url, {"username": "x@test.ug", "password": "bad"}).status_code
        for _ in range(12)
    ]
    assert statuses[0] == 200
    assert statuses[-1] == 429
    cache.clear()


def test_treasurer_role_is_retired(organiser):
    """Money is on Custospark Events (2026-12-12): no Treasurer role or group."""
    from django.contrib.auth.models import Group

    assert has_role(organiser, Role.ORGANISER)
    assert not hasattr(Role, "TREASURER")
    assert not Group.objects.filter(name="Treasurer").exists()


def test_superuser_does_not_implicitly_hold_roles(super_admin):
    assert is_super_admin(super_admin)
    assert not has_role(super_admin, Role.APPROVER)
    assert is_committee(super_admin)


def test_inactive_user_has_no_roles(organiser):
    organiser.is_active = False
    organiser.save()
    organiser = User.objects.get(pk=organiser.pk)
    assert not has_role(organiser, Role.ORGANISER)


def test_role_changes_are_audited(student):
    group = Group.objects.get(name=Role.APPROVER.value)
    student.groups.add(group)
    student.groups.remove(group)
    actions = list(
        AuditLog.objects.filter(object_type="accounts.user", object_id=str(student.pk))
        .order_by("at", "pk")
        .values_list("action", "changes")
    )
    assert actions == [
        ("role.granted", {"roles": ["Approver"]}),
        ("role.revoked", {"roles": ["Approver"]}),
    ]


def test_role_change_records_the_acting_admin(client, super_admin, student):
    client.force_login(super_admin)
    group = Group.objects.get(name=Role.ORGANISER.value)
    response = client.post(
        reverse("admin:accounts_user_change", args=[student.pk]),
        {
            "email": student.email,
            "full_name": student.full_name,
            "groups": [group.pk],
            "is_active": "on",
        },
    )
    assert response.status_code == 302, response.content[:500]
    entry = AuditLog.objects.get(action="role.granted", object_id=str(student.pk))
    assert entry.actor == super_admin


def test_superuser_flag_change_is_audited(student):
    student.is_superuser = True
    student.save()
    entry = AuditLog.objects.get(action="role.admin_flags_changed")
    assert entry.changes == {"is_superuser": [False, True]}


def test_there_is_no_public_sign_up(client):
    from django.urls import NoReverseMatch

    with pytest.raises(NoReverseMatch):
        reverse("accounts:signup")
    assert client.get("/accounts/signup/").status_code == 404
    assert "Create a" not in client.get(reverse("accounts:login")).content.decode()
