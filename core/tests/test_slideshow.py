from __future__ import annotations

import io

import pytest
from django.test import override_settings
from django.urls import reverse
from django.utils.html import escape
from PIL import Image

from core.models import HeroSlide, SiteSettings
from core.seed import BADGE_ALT, SLIDE_FILES, photo_credits, seed_photos, seed_site_settings

pytestmark = pytest.mark.django_db


def test_home_slideshow_loads_only_the_first_photo_up_front(client):
    seed_photos()
    html = client.get(reverse("core:home")).content.decode()
    assert (
        html.count('aria-roledescription="slide"') == HeroSlide.objects.count() == len(SLIDE_FILES)
    )
    first, *rest = HeroSlide.objects.all()
    assert f'alt="{escape(first.alt_text)}"' in html and 'fetchpriority="high"' in html
    for slide in rest:  # later photos carry data-src only, filled in by the script
        name = slide.renditions[min(slide.renditions, key=int)]
        assert f'data-src="/media/{name}"' in html and f' src="/media/{name}"' not in html
    # No visible controls or captions; a pause button appears on keyboard focus (WCAG 2.2.2),
    # and stays hidden without JavaScript.
    assert "data-slide-toggle hidden" in html and "focus:not-sr-only" in html
    assert "data-slide-controls" not in html and "data-slide-count" not in html
    assert "data-slide-caption" not in html
    assert "js/slideshow.js" in html


def test_inactive_slides_are_not_shown_and_no_slides_means_no_script(client):
    seed_photos()
    HeroSlide.objects.update(is_active=False)
    html = client.get(reverse("core:home")).content.decode()
    assert 'aria-roledescription="slide"' not in html and "js/slideshow.js" not in html


def test_seed_loads_the_badge_only_from_a_local_file(tmp_path, client):
    missing = tmp_path / "badge.png"
    with override_settings(BRAND_LOGO_FILE=str(missing)):
        assert not seed_site_settings().brand_logo
    buf = io.BytesIO()
    Image.new("RGBA", (90, 80), (200, 0, 0, 255)).save(buf, "PNG")
    missing.write_bytes(buf.getvalue())
    with override_settings(BRAND_LOGO_FILE=str(missing)):
        site = seed_site_settings()
    assert site.brand_logo and site.brand_logo_alt == BADGE_ALT
    header = client.get(reverse("core:home")).content.decode().split("</header>")[0]
    assert f'alt="{BADGE_ALT}"' in header
    SiteSettings.objects.update(branding_enabled=False)  # NFR-07: hidden with branding off
    header = client.get(reverse("core:home")).content.decode().split("</header>")[0]
    assert BADGE_ALT not in header


def test_every_seed_photo_is_freely_licensed_and_credited(client, career_week, monkeypatch):
    credits = photo_credits()
    for c in credits.values():
        assert c["license"].startswith(("CC BY", "CC0", "Public domain")), c
        assert c["author"] and c["alt"] and c["page"].startswith("https://commons.wikimedia.org/")
    fair = career_week.fair_event
    monkeypatch.setattr("core.seed.EVENT_COVERS", {fair.slug: SLIDE_FILES[2]})
    monkeypatch.setattr("core.seed.SERIES_HEROES", {career_week.slug: SLIDE_FILES[4]})
    seed_photos()
    fair.refresh_from_db()
    assert fair.cover_image and fair.cover_image_credit.startswith("Photo: ")
    html = client.get(fair.get_absolute_url()).content.decode()
    assert escape(fair.cover_image_credit) in html and fair.cover_image_credit_url in html
    page = client.get(reverse("core:photo_credits")).content.decode()
    for slide in HeroSlide.objects.all():
        assert escape(slide.credit) in page
    assert fair.title in page and career_week.name in page


def test_slide_credits_are_on_the_credits_page_linked_from_about(client):
    # CC BY-SA attribution: the hero shows no captions, so every slide is credited on
    # /photo-credits/, linked from the About page (in the top menu on every page).
    seed_photos()
    home = client.get(reverse("core:home")).content.decode()
    assert reverse("core:about") in home
    about = client.get(reverse("core:about")).content.decode()
    assert reverse("core:photo_credits") in about
    credits = client.get(reverse("core:photo_credits")).content.decode()
    for slide in HeroSlide.objects.exclude(credit=""):
        assert escape(slide.credit) in credits and slide.credit_url in credits


def test_gallery_photos_are_credited(client, career_week):
    from archive.models import GalleryImage
    from archive.seed import FOOTBALL_PHOTOS, seed_gallery

    seed_gallery(series=career_week, files=FOOTBALL_PHOTOS)
    photo = GalleryImage.objects.get(series=career_week, order=1)
    assert photo.credit.startswith("Photo: ") and photo.credit_url
    page = client.get(reverse("core:photo_credits")).content.decode()
    assert escape(photo.credit) in page and f"Gallery: {career_week.name}" in page


def test_slides_get_large_sharp_copies_for_big_screens(tmp_path, settings):
    """Full-screen photos: copies up to 2560 px (higher quality); other photos stop at 1440."""
    import io

    from django.core.files.base import ContentFile
    from django.core.management import call_command
    from PIL import Image

    settings.MEDIA_ROOT = str(tmp_path)
    buf = io.BytesIO()
    Image.new("RGB", (3000, 2000), "green").save(buf, "JPEG")
    slide = HeroSlide(alt_text="Lab")
    slide.image.save("big.jpg", ContentFile(buf.getvalue()), save=False)
    slide.save()
    assert sorted(map(int, slide.renditions)) == [480, 960, 1440, 1920, 2560]
    call_command("regenerate_renditions")
    slide.refresh_from_db()
    assert sorted(map(int, slide.renditions)) == [480, 960, 1440, 1920, 2560]


def test_each_slide_shows_its_title_description_and_read_more(client, tmp_path, settings):
    import io

    from django.core.files.uploadedfile import SimpleUploadedFile
    from PIL import Image as PILImage

    settings.MEDIA_ROOT = tmp_path
    buf = io.BytesIO()
    PILImage.new("RGB", (40, 30), "green").save(buf, "JPEG")
    HeroSlide.objects.all().delete()
    HeroSlide.objects.create(
        image=SimpleUploadedFile("a.jpg", buf.getvalue(), "image/jpeg"),
        alt_text="Students on the lawn",
        caption="Career Fair 2027",
        description="Pitch your project to employers.",
        link_url="/events/",
    )
    HeroSlide.objects.create(
        image=SimpleUploadedFile("b.jpg", buf.getvalue(), "image/jpeg"), alt_text="The CoCIS block"
    )
    body = client.get("/").content.decode()
    assert "Career Fair 2027" in body and "Pitch your project to employers." in body
    assert 'href="/events/"' in body and "Read more" in body
    assert '<p class="slide-caption-title">The CoCIS block</p>' in body  # no title: description


def test_read_more_link_must_be_a_site_path_or_web_address():
    from django.core.exceptions import ValidationError

    from core.models import validate_link

    validate_link("/events/career-fair-2027/")
    validate_link("https://example.org/page")
    for bad in ("javascript:alert(1)", "//evil.example", "events"):
        with pytest.raises(ValidationError):
            validate_link(bad)
