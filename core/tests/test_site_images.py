"""Site images pages: the Super-admin adds, changes and removes every picture without the
Django admin; uploads lose their EXIF/GPS data; removing a cover never deletes the event."""

from __future__ import annotations

import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from core.models import AuditLog, HeroSlide
from events.models import Event
from events.tests.factories import make_event

pytestmark = pytest.mark.django_db


def jpeg_with_gps() -> bytes:
    img = Image.new("RGB", (8, 8), "blue")
    exif = Image.Exif()
    exif[0x8825] = {2: (0.0, 19.0, 0.0)}  # GPSInfo
    exif[0x010F] = "PhoneMaker"  # Make
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif)
    return buf.getvalue()


def upload(name: str = "p.jpg") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, jpeg_with_gps(), content_type="image/jpeg")


def test_only_the_super_admin_gets_in(client, treasurer, organiser):
    slide = HeroSlide.objects.create(image=upload(), alt_text="x")
    for user in (treasurer, organiser):
        client.force_login(user)
        for url in (
            reverse("core:images"),
            reverse("core:image_add", args=["slides"]),
            reverse("core:image_edit", args=["slides", slide.pk]),
            reverse("core:image_remove", args=["slides", slide.pk]),
        ):
            assert client.get(url).status_code == 403, url


def test_add_a_slide_strips_location_data(client, super_admin):
    client.force_login(super_admin)
    r = client.post(
        reverse("core:image_add", args=["slides"]),
        {"image": upload(), "alt_text": "Students at the Fair", "caption": "", "order": 1,
         "is_active": "on"},
    )  # fmt: skip
    assert r.status_code == 302
    slide = HeroSlide.objects.get()
    with Image.open(slide.image) as img:
        assert not img.getexif()
    assert AuditLog.objects.filter(action="image.added").exists()
    html = client.get(reverse("core:images")).content.decode()
    assert 'alt="Students at the Fair"' in html
    assert reverse("core:image_edit", args=["slides", slide.pk]) in html


def test_description_is_required(client, super_admin):
    client.force_login(super_admin)
    r = client.post(reverse("core:image_add", args=["slides"]), {"image": upload(), "order": 0})
    assert r.status_code == 200 and not HeroSlide.objects.exists()


def test_cover_add_picks_the_event_then_edits_it(client, super_admin, organiser):
    event = make_event(owner=organiser)
    client.force_login(super_admin)
    r = client.get(reverse("core:image_add", args=["covers"]))
    assert event.title in r.content.decode()
    r = client.get(reverse("core:image_add", args=["covers"]), {"pick": event.pk})
    assert r.url == reverse("core:image_edit", args=["covers", event.pk])
    r = client.post(r.url, {"cover_image": upload(), "cover_image_alt": "The Fair hall"})
    assert r.status_code == 302
    event.refresh_from_db()
    assert event.cover_image and event.cover_image_alt == "The Fair hall"


def test_removing_a_cover_keeps_the_event(client, super_admin, organiser):
    event = make_event(owner=organiser)
    event.cover_image = upload()
    event.cover_image_alt = "Hall"
    event.save()
    client.force_login(super_admin)
    url = reverse("core:image_remove", args=["covers", event.pk])
    assert client.get(url).status_code == 200
    assert client.post(url).status_code == 302
    event.refresh_from_db()
    assert Event.objects.filter(pk=event.pk).exists() and not event.cover_image


def test_removing_a_slide_deletes_it(client, super_admin):
    slide = HeroSlide.objects.create(image=upload(), alt_text="x")
    client.force_login(super_admin)
    client.post(reverse("core:image_remove", args=["slides", slide.pk]))
    assert not HeroSlide.objects.exists()


def test_unknown_kind_is_404(client, super_admin):
    client.force_login(super_admin)
    assert client.get(reverse("core:image_add", args=["nope"])).status_code == 404
