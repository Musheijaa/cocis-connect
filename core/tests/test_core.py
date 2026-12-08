from __future__ import annotations

import io
import os
import subprocess
import sys

import pytest
from django.conf import settings
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import override_settings
from django.urls import URLPattern, URLResolver, get_resolver, reverse
from PIL import Image

from accounts.models import User
from core.emails import deliver, queue_email
from core.models import EmailOutbox, SiteSettings
from core.templatetags.ugx import ugx, ugx_plain
from core.validators import validate_image_upload

pytestmark = pytest.mark.django_db


# --- Pages -----------------------------------------------------------------------------------


def test_home_is_public_and_accessible(client):
    response = client.get(reverse("core:home"))
    assert response.status_code == 200
    html = response.content.decode()
    assert 'href="#main"' in html  # skip link
    assert '<html lang="en-GB">' in html
    assert 'property="og:title"' in html
    assert reverse("core:privacy") in html


def test_privacy_page_is_public(client):
    response = client.get(reverse("core:privacy"))
    assert response.status_code == 200
    assert "Data Protection and Privacy Act, 2019" in response.content.decode()


def test_unknown_page_uses_friendly_404(client):
    response = client.get("/no-such-page/")
    assert response.status_code == 404


# --- Deny by default -------------------------------------------------------------------------


def test_manage_requires_login(client):
    response = client.get(reverse("core:manage"))
    assert response.status_code == 302
    assert response["Location"].startswith(reverse("accounts:login"))


def test_manage_forbidden_for_students(client, student):
    client.force_login(student)
    assert client.get(reverse("core:manage")).status_code == 403


@pytest.mark.parametrize(
    "fixture", ["organiser", "treasurer", "approver", "election_officer", "super_admin"]
)
def test_manage_allowed_for_committee_roles(client, request, fixture):
    client.force_login(request.getfixturevalue(fixture))
    assert client.get(reverse("core:manage")).status_code == 200


def _walk(patterns, prefix=""):
    for p in patterns:
        if isinstance(p, URLResolver):
            yield from _walk(p.url_patterns, prefix + str(p.pattern))
        elif isinstance(p, URLPattern):
            yield prefix + str(p.pattern), p.callback


def test_every_manage_view_has_an_access_check():
    """Deny by default: any view under /manage/ must be wrapped in core.permissions.require."""
    manage_views = [
        (route, cb)
        for route, cb in _walk(get_resolver().url_patterns)
        if route.startswith("manage/")
    ]
    assert manage_views, "expected at least one /manage/ route"
    unguarded = [route for route, cb in manage_views if not hasattr(cb, "access_check")]
    assert unguarded == []


# --- Money formatting ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "amount,expected",
    [(41790500, "UGX 41,790,500"), (0, "UGX 0"), (5000, "UGX 5,000"), (None, "")],
)
def test_ugx_filter(amount, expected):
    assert ugx(amount) == expected


def test_ugx_plain():
    assert ugx_plain(69790500) == "69,790,500"


# --- Site settings ---------------------------------------------------------------------------


def test_site_settings_is_a_singleton():
    a = SiteSettings.load()
    b = SiteSettings(site_name="Other")
    b.save()
    assert SiteSettings.objects.count() == 1
    assert a.pk == b.pk == 1
    assert SiteSettings.load().site_name == "Other"


def test_donation_presets_parse():
    s = SiteSettings.load()
    assert s.donation_preset_amounts == [20000, 50000, 100000]
    assert s.donation_minimum_ugx == 5000


# --- Email outbox ----------------------------------------------------------------------------


def _write_test_template(tmp_path):
    (tmp_path / "t").mkdir()
    (tmp_path / "t" / "hello.txt").write_text("Hello {{ name }} from {{ site_settings.site_name }}")
    (tmp_path / "t" / "hello.html").write_text("<p>Hello {{ name }}</p>")
    templates = [dict(settings.TEMPLATES[0])]
    templates[0]["DIRS"] = [str(tmp_path)]
    return templates


def test_queued_email_is_sent_after_commit(tmp_path, django_capture_on_commit_callbacks):
    with (
        override_settings(TEMPLATES=_write_test_template(tmp_path)),
        django_capture_on_commit_callbacks(execute=True),
    ):
        message = queue_email(
            "a@test.ug",
            "Hi",
            "t/hello",
            {"name": "Ann"},
            attachments=[("a.txt", b"x", "text/plain")],
        )
    message.refresh_from_db()
    assert message.sent_at is not None
    assert len(mail.outbox) == 1
    sent = mail.outbox[0]
    assert sent.body == "Hello Ann from CoCIS Events Hub"
    assert sent.alternatives[0][0] == "<p>Hello Ann</p>"
    assert sent.attachments[0][0] == "a.txt"


def test_failed_email_stays_queued_and_is_retried(tmp_path):
    with override_settings(TEMPLATES=_write_test_template(tmp_path)):
        message = queue_email("a@test.ug", "Hi", "t/hello", {"name": "Ann"}, send_now=False)
    with override_settings(EMAIL_BACKEND="core.tests.failing_backend.FailingBackend"):
        assert deliver(message.pk) is False
    message.refresh_from_db()
    assert message.sent_at is None
    assert message.attempts == 1
    assert "SMTP down" in message.last_error
    assert message.next_attempt_at is not None

    # Not due yet: send_outbox skips it.
    call_command("send_outbox", stdout=io.StringIO())
    assert len(mail.outbox) == 0

    EmailOutbox.objects.filter(pk=message.pk).update(next_attempt_at=None)
    call_command("send_outbox", stdout=io.StringIO())
    message.refresh_from_db()
    assert message.sent_at is not None
    assert message.attempts == 2
    assert len(mail.outbox) == 1

    # Delivering again never re-sends.
    assert deliver(message.pk) is True
    assert len(mail.outbox) == 1


def test_password_reset_goes_through_outbox(client, student):
    response = client.post(reverse("accounts:password_reset"), {"email": student.email})
    assert response.status_code == 302
    message = EmailOutbox.objects.get()
    assert message.to == [student.email]
    assert "/accounts/reset/" in message.body_text


# --- Uploads ---------------------------------------------------------------------------------


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(buf, "PNG")
    return buf.getvalue()


def test_image_validator_accepts_png():
    validate_image_upload(SimpleUploadedFile("a.png", _png_bytes(), "image/png"))


def test_image_validator_rejects_non_images():
    with pytest.raises(ValidationError):
        validate_image_upload(SimpleUploadedFile("a.png", b"not an image", "image/png"))


def test_image_validator_rejects_files_over_5mb():
    big = SimpleUploadedFile("a.png", _png_bytes(), "image/png")
    big.size = 5 * 1024 * 1024 + 1
    with pytest.raises(ValidationError, match="5 MB"):
        validate_image_upload(big)


# --- Seed ------------------------------------------------------------------------------------


@override_settings(DEBUG=True)
def test_seed_creates_one_user_per_role_and_is_idempotent():
    call_command("seed", stdout=io.StringIO())
    call_command("seed", stdout=io.StringIO())
    assert User.objects.filter(email="organiser@example.com", groups__name="Organiser").exists()
    assert User.objects.filter(email="treasurer@example.com", groups__name="Treasurer").exists()
    assert User.objects.filter(email="approver@example.com", groups__name="Approver").exists()
    assert User.objects.filter(
        email="officer@example.com", groups__name="Election Officer"
    ).exists()
    assert User.objects.get(email="superadmin@example.com").is_superuser
    assert User.objects.get(email="candidate@example.com").is_candidate
    assert User.objects.get(email="student@example.com").check_password("changeme")
    assert User.objects.filter(email__endswith="@example.com").count() == 8


def test_seed_refuses_without_debug():
    from django.core.management.base import CommandError

    with pytest.raises(CommandError):
        call_command("seed", stdout=io.StringIO())


# --- Deployment checks -----------------------------------------------------------------------


def test_production_settings_pass_check_deploy():
    env = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "config.settings.prod",
        "SECRET_KEY": "test-only-" + "x" * 60 + "-AbC123!@#",
        "ALLOWED_HOSTS": "example.com",
    }
    result = subprocess.run(
        [sys.executable, "manage.py", "check", "--deploy", "--fail-level", "WARNING"],
        cwd=settings.BASE_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@override_settings(DEBUG=True)
def test_seed_loads_career_week_facts_from_the_spec():
    """Spec §2 figures must come through the seed exactly."""
    from events.models import Event, EventSeries
    from programme.progress import contribution_progress, sponsorship_progress
    from sponsors.models import SponsorTier

    call_command("seed", stdout=io.StringIO())
    series = EventSeries.objects.get(slug="career-week-2027")
    fair, dinner = series.fair_event, series.dinner_event
    assert (fair.budget_ugx, fair.sponsorship_target_ugx) == (25_690_500, 25_690_500)
    assert (dinner.budget_ugx, dinner.sponsorship_target_ugx) == (44_100_000, 16_100_000)
    assert dinner.contribution_target_ugx == 28_000_000
    assert fair.budget_ugx + dinner.budget_ugx == 69_790_500
    assert sponsorship_progress(series).target == 41_790_500
    assert contribution_progress(series).target == 28_000_000
    assert (
        fair.starts_at.date().isoformat() == "2027-03-18"
        and fair.venue == "CoCIS, Makerere University"
    )
    assert (
        dinner.starts_at.date().isoformat() == "2027-03-20"
        and dinner.venue == "Arirang Hotel, Kampala"
    )
    assert list(SponsorTier.objects.values_list("name", "min_amount_ugx", "max_slots")) == [
        ("Gold (Lead Sponsor)", 12_000_000, 1),
        ("Platinum", 6_000_000, 3),
        ("Silver", 2_000_000, 6),
        ("Exhibitor", 0, None),
    ]
    assert Event.objects.filter(series=series).count() == 2
