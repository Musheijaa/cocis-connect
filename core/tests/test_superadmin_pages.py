"""Super-admin pages in the admin area: people and roles, activity log, failed emails."""

from __future__ import annotations

import pytest
from django.urls import reverse

from accounts.models import User
from accounts.roles import Role
from conftest import make_user
from core.audit import audit
from core.models import AuditLog, EmailOutbox

pytestmark = pytest.mark.django_db


def urls(person_pk: int, email_pk: int) -> list[tuple[str, str]]:
    return [
        ("get", reverse("core:people")),
        ("get", reverse("core:invite")),
        ("get", reverse("core:person", args=[person_pk])),
        ("get", reverse("core:activity")),
        ("get", reverse("core:emails")),
        ("get", reverse("core:images")),
        ("post", reverse("core:email_retry", args=[email_pk])),
    ]


@pytest.fixture
def failed_email(db):
    return EmailOutbox.objects.create(
        to=["x@example.com"],
        subject="Your ticket",
        body_text="hi",
        attempts=2,
        last_error="SMTP down",
    )


def test_only_the_super_admin_gets_in(
    client, organiser, treasurer, approver, student, failed_email
):
    for user in (organiser, treasurer, approver, student):
        client.force_login(user)
        for method, url in urls(organiser.pk, failed_email.pk):
            assert getattr(client, method)(url).status_code == 403, (user.email, url)


def test_super_admin_opens_every_page(client, super_admin, organiser, failed_email):
    client.force_login(super_admin)
    for method, url in urls(organiser.pk, failed_email.pk):
        if method == "get":
            assert client.get(url).status_code == 200, url
    html = client.get(reverse("core:manage")).content.decode()
    # The sidebar has no Administration or Reports section (user decision 2026-12-10).
    for label in ("Administration", "People and roles", "Activity log", "Impact reports"):
        assert label not in html


def test_giving_and_removing_roles_is_audited(client, super_admin, student):
    client.force_login(super_admin)
    url = reverse("core:person", args=[student.pk])
    assert client.post(url, {"roles": ["Organiser"], "is_active": "on"}).status_code == 302
    assert set(student.groups.values_list("name", flat=True)) == {"Organiser"}
    assert AuditLog.objects.filter(action="role.granted", object_id=str(student.pk)).exists()
    client.post(url, {"roles": [], "is_active": "on"})
    assert not student.groups.exists()
    assert AuditLog.objects.filter(action="role.revoked", object_id=str(student.pk)).exists()


def test_locking_an_account(client, super_admin, organiser):
    client.force_login(super_admin)
    client.post(reverse("core:person", args=[organiser.pk]), {"roles": ["Organiser"]})
    organiser.refresh_from_db()
    assert not organiser.is_active
    assert AuditLog.objects.filter(action="user.locked", actor=super_admin).exists()


def test_cannot_lock_yourself_or_remove_the_only_treasurer(client, super_admin, treasurer):
    client.force_login(super_admin)
    r = client.post(reverse("core:person", args=[super_admin.pk]), {"roles": []})
    assert r.status_code == 200 and "lock your own" in r.content.decode()
    super_admin.refresh_from_db()
    assert super_admin.is_active
    r = client.post(reverse("core:person", args=[treasurer.pk]), {"roles": [], "is_active": "on"})
    assert "only Treasurer" in r.content.decode()
    assert treasurer.groups.filter(name="Treasurer").exists()
    make_user("t2@test.ug", Role.TREASURER)
    client.post(reverse("core:person", args=[treasurer.pk]), {"roles": [], "is_active": "on"})
    assert not treasurer.groups.exists()


def test_no_superuser_flag_from_the_form(client, super_admin, organiser):
    client.force_login(super_admin)
    client.post(
        reverse("core:person", args=[organiser.pk]),
        {"roles": ["Organiser"], "is_active": "on", "is_superuser": "on"},
    )
    organiser.refresh_from_db()
    assert not organiser.is_superuser


def test_invite_sends_a_set_password_link(client, super_admin):
    client.force_login(super_admin)
    r = client.post(
        reverse("core:invite"),
        {"full_name": "Nora Sample", "email": "Nora@Example.com", "roles": ["Approver"]},
    )
    assert r.status_code == 302
    nora = User.objects.get(email="nora@example.com")
    assert not nora.has_usable_password()
    assert set(nora.groups.values_list("name", flat=True)) == {"Approver"}
    mail = EmailOutbox.objects.get(to=["nora@example.com"])
    assert "/reset/" in mail.body_text and "choose your password" in mail.body_text
    assert AuditLog.objects.filter(action="user.invited").exists()
    r = client.post(reverse("core:invite"), {"full_name": "Again", "email": "nora@example.com"})
    assert "already has an account" in r.content.decode()


def test_activity_log_filters(client, super_admin, organiser):
    audit(organiser, "offline_payment.recorded", object_type="x", object_id=1)
    audit(super_admin, "event.published", object_type="y", object_id=2)
    client.force_login(super_admin)
    money = client.get(reverse("core:activity") + "?area=money").content.decode()
    assert "Offline payment recorded" in money and "Event published" not in money
    who = client.get(reverse("core:activity") + "?who=organiser").content.decode()
    assert "Offline payment recorded" in who and "Event published" not in who


def test_retry_a_failed_email(client, super_admin, failed_email):
    client.force_login(super_admin)
    assert "Your ticket" in client.get(reverse("core:emails")).content.decode()
    client.post(reverse("core:email_retry", args=[failed_email.pk]))
    failed_email.refresh_from_db()
    assert failed_email.sent_at is not None  # locmem backend in tests
    assert AuditLog.objects.filter(action="email.retried").exists()


def test_site_images_lists_every_picture_with_edit_and_delete(client, super_admin):
    from django.core.files.uploadedfile import SimpleUploadedFile

    from core.models import HeroSlide
    from core.tests.test_core import _png_bytes

    slide = HeroSlide.objects.create(
        image=SimpleUploadedFile("s.png", _png_bytes(), content_type="image/png"),
        alt_text="Students at the Fair",
    )
    client.force_login(super_admin)
    html = client.get(reverse("core:images")).content.decode()
    assert "Home slideshow" in html and "Partner logos" in html and "Site logo" in html
    assert reverse("admin:core_heroslide_change", args=[slide.pk]) in html
    assert reverse("admin:core_heroslide_delete", args=[slide.pk]) in html
    assert reverse("admin:core_heroslide_add") in html
    assert 'alt="Students at the Fair"' in html
