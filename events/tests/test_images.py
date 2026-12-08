"""NFR-02/03/05: image uploads become WebP renditions; alt text is required."""

from __future__ import annotations

import io

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from events.tests.factories import make_event

pytestmark = pytest.mark.django_db


def jpeg(width=2000, height=1000) -> SimpleUploadedFile:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), "navy").save(buf, "JPEG")
    return SimpleUploadedFile("cover.jpg", buf.getvalue(), "image/jpeg")


def test_cover_image_gets_webp_renditions(organiser, client):
    event = make_event(organiser)
    event.cover_image = jpeg()
    event.cover_image_alt = "Students at the fair"
    event.save()
    event.refresh_from_db()
    assert set(event.cover_renditions) == {"480", "960", "1440"}
    name = event.cover_renditions["480"]
    assert name.endswith(".webp")
    with event.cover_image.storage.open(name) as f, Image.open(f) as img:
        assert img.format == "WEBP" and img.width == 480

    html = client.get(event.get_absolute_url()).content.decode()
    assert "srcset=" in html and "480w" in html and 'alt="Students at the fair"' in html
    assert 'fetchpriority="high"' in html


def test_small_image_stops_at_its_own_width(organiser):
    event = make_event(organiser)
    event.cover_image = jpeg(600, 300)
    event.cover_image_alt = "Small"
    event.save()
    assert set(event.cover_renditions) == {"480", "960"}


def test_alt_text_required_with_cover_image(organiser):
    event = make_event(organiser)
    event.cover_image = jpeg(10, 10)
    with pytest.raises(ValidationError) as exc:
        event.full_clean()
    assert "cover_image_alt" in exc.value.message_dict


def test_form_rejects_non_image_upload(client, organiser):
    client.force_login(organiser)
    response = client.post(
        reverse("events_manage:create"),
        {
            "title": "Bad upload",
            "summary": "x",
            "type": "tech",
            "audience": "all",
            "starts_at": "2027-02-01T17:00",
            "ends_at": "2027-02-01T18:00",
            "venue": "Lab",
            "order_in_series": 0,
            "programme-TOTAL_FORMS": "0",
            "programme-INITIAL_FORMS": "0",
            "cover_image": SimpleUploadedFile("x.jpg", b"not an image", "image/jpeg"),
            "cover_image_alt": "x",
        },
    )
    assert response.status_code == 200
    assert "Bad upload" not in [e.title for e in organiser.owned_events.all()]
