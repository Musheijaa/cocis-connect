"""The college's own photos come from a git-ignored folder; the seed places them by manifest."""

from __future__ import annotations

import json
from io import BytesIO

import pytest
from PIL import Image

from archive.models import GalleryImage
from core.local_photos import seed_local_photos
from core.models import HeroSlide
from events.models import Event

pytestmark = pytest.mark.django_db


def jpeg() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (40, 30), "green").save(buf, "JPEG")
    return buf.getvalue()


def test_does_nothing_without_the_folder(settings, tmp_path):
    settings.LOCAL_PHOTOS_DIR = str(tmp_path / "missing")
    seed_local_photos()
    assert not HeroSlide.objects.exists()


def test_places_photos_and_is_idempotent(settings, tmp_path, organiser, approver):
    settings.LOCAL_PHOTOS_DIR = str(tmp_path)
    (tmp_path / "a.jpg").write_bytes(jpeg())
    (tmp_path / "photos.json").write_text(
        json.dumps(
            {
                "events": [
                    {
                        "slug": "symposium",
                        "title": "Symposium",
                        "type": "tech",
                        "starts_at": "2025-11-20T09:00:00+03:00",
                        "ends_at": "2025-11-20T16:00:00+03:00",
                    }
                ],
                "photos": [
                    {
                        "file": "a.jpg",
                        "alt": "A lab",
                        "use": ["slide", "cover:symposium", "gallery:symposium"],
                    },
                    {"file": "not-there.jpg", "alt": "Skipped", "use": ["slide"]},
                ],
            }
        )
    )
    old = HeroSlide.objects.create(image="x.jpg", alt_text="Commons photo", order=1)
    for _ in range(2):
        seed_local_photos()
    event = Event.objects.get(slug="symposium")
    assert event.status == Event.Status.PUBLISHED and event.cover_image_alt == "A lab"
    assert list(HeroSlide.objects.order_by("order").values_list("alt_text", flat=True)) == [
        "A lab",
        "Commons photo",
    ]
    old.refresh_from_db()
    assert old.order == 101
    assert GalleryImage.objects.filter(event=event).count() == 1


def test_flyers_are_added_once_and_shown(settings, tmp_path, client, organiser):
    from events.tests.factories import make_event

    settings.LOCAL_PHOTOS_DIR = str(tmp_path)
    event = make_event(organiser, title="Dinner")
    (tmp_path / "flyer.jpg").write_bytes(jpeg())
    (tmp_path / "photos.json").write_text(
        json.dumps(
            {
                "photos": [
                    {"file": "flyer.jpg", "alt": "Tickets 120K", "use": [f"flyer:{event.slug}"]}
                ]
            }
        )
    )
    seed_local_photos()
    seed_local_photos()
    assert event.flyers.count() == 1
    page = client.get(event.get_absolute_url()).content.decode()
    assert 'alt="Tickets 120K"' in page  # the flyer is the page's header image


def test_a_better_file_replaces_the_stored_copy(settings, tmp_path, organiser, approver):
    settings.LOCAL_PHOTOS_DIR = str(tmp_path)
    (tmp_path / "photos.json").write_text(
        json.dumps({"photos": [{"file": "a.jpg", "alt": "A lab", "use": ["slide"]}]})
    )
    (tmp_path / "a.jpg").write_bytes(jpeg())
    seed_local_photos()
    first = HeroSlide.objects.get().image.name
    buf = BytesIO()
    Image.new("RGB", (400, 300), "blue").save(buf, "JPEG")  # sharper original, new size
    (tmp_path / "a.jpg").write_bytes(buf.getvalue())
    seed_local_photos()
    slide = HeroSlide.objects.get()
    assert slide.image.name != first and slide.image.size == len(buf.getvalue())
    seed_local_photos()  # unchanged now: kept as is
    assert HeroSlide.objects.get().image.name == slide.image.name


def test_only_the_first_flyer_shows_the_rest_open_on_request(client, organiser):
    from django.core.files.base import ContentFile

    from events.models import Flyer
    from events.tests.factories import make_event

    event = make_event(organiser, title="Dinner")
    for order, label in ((1, "Tickets"), (2, "Installments")):
        Flyer.objects.create(
            event=event,
            image=ContentFile(jpeg(), name=f"{label}.jpg"),
            alt_text=f"{label} flyer text",
            label=label,
            order=order,
        )
    page = client.get(event.get_absolute_url()).content.decode()
    button = page.index("See the installments flyer")  # inside <details>, closed by default
    folded = page.rindex("<details", 0, button)
    assert page.index('alt="Tickets flyer text"') < folded
    assert "<details open" not in page[folded : folded + 20]
    assert page.index('alt="Installments flyer text"') > button


def test_with_own_photos_the_commons_photos_are_not_used(settings, tmp_path, career_week):
    from core.seed import seed_photos

    seed_photos()  # no own photos yet: the Commons fallback is used
    assert HeroSlide.objects.filter(credit__contains="Wikimedia").exists()
    settings.LOCAL_PHOTOS_DIR = str(tmp_path)
    (tmp_path / "a.jpg").write_bytes(jpeg())
    (tmp_path / "photos.json").write_text(
        json.dumps({"photos": [{"file": "a.jpg", "alt": "Our lab", "use": ["slide"]}]})
    )
    seed_photos()
    seed_local_photos()
    assert list(HeroSlide.objects.values_list("alt_text", flat=True)) == ["Our lab"]
    assert not GalleryImage.objects.filter(credit__contains="Wikimedia").exists()
    assert not Event.objects.filter(cover_image_credit__contains="Wikimedia").exists()
    career_week.refresh_from_db()
    assert "Wikimedia" not in career_week.hero_image_credit
