from __future__ import annotations

import io

import pytest
from django.test import override_settings
from django.urls import reverse
from PIL import Image

from core.models import HeroSlide, SiteSettings
from core.seed import BADGE_ALT, seed_hero_slides, seed_site_settings

pytestmark = pytest.mark.django_db


def test_home_slideshow_loads_only_the_first_photo_up_front(client):
    seed_hero_slides()
    html = client.get(reverse("core:home")).content.decode()
    assert html.count('aria-roledescription="slide"') == HeroSlide.objects.count() == 4
    first, *rest = HeroSlide.objects.all()
    assert f'alt="{first.alt_text}"' in html and 'fetchpriority="high"' in html
    for slide in rest:  # later photos carry data-src only, filled in by the script
        name = slide.renditions[min(slide.renditions, key=int)]
        assert f'data-src="/media/{name}"' in html and f' src="/media/{name}"' not in html
    # Controls stay hidden without JavaScript; a pause button is provided (WCAG 2.2.2).
    assert "data-slide-controls hidden" in html and 'aria-label="Pause slideshow"' in html
    assert "js/slideshow.js" in html


def test_inactive_slides_are_not_shown_and_no_slides_means_no_script(client):
    seed_hero_slides()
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
