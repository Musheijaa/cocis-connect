"""NFR-07 neutral by default; College branding only behind the setting; NFR-03 contrast."""

from __future__ import annotations

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from core.branding import contrast, palette, theme_css, validate_brand_colour
from core.models import SiteSettings

pytestmark = pytest.mark.django_db


def test_neutral_by_default(client):
    html = client.get(reverse("core:home")).content.decode()
    assert "Makerere" not in html and "<style>" not in html
    assert "Student events" in html  # neutral line under the site name


def test_branding_switch_shows_organisation_and_colours(client):
    s = SiteSettings.load()
    s.brand_primary, s.brand_accent = "#7a1f2b", "#c9a227"
    s.save()
    assert theme_css(s) == ""  # colours alone do nothing while branding is off
    s.branding_enabled = True
    s.save()
    css = theme_css(s)
    assert "--color-brand-700:#7a1f2b" in css and "--color-accent:#c9a227" in css
    html = client.get(reverse("core:home")).content.decode()
    assert "Makerere University" in html and "--color-brand-700:#7a1f2b" in html


def test_brand_colour_must_carry_white_text():
    validate_brand_colour("#7a1f2b")
    with pytest.raises(ValidationError, match="hard to read"):
        validate_brand_colour("#f5c518")
    with pytest.raises(ValidationError, match="#RRGGBB"):
        validate_brand_colour("maroon")
    shades = palette("#7a1f2b")
    assert contrast(shades["brand-800"], "#ffffff") > contrast(shades["brand-700"], "#ffffff")


def test_logo_needs_alt_text():
    s = SiteSettings.load()
    s.brand_logo = "branding/logo.png"
    with pytest.raises(ValidationError):
        s.clean()
    s.brand_logo_alt = "College logo"
    s.clean()
    assert s.show_brand_logo is False  # not shown until branding is on
    assert s.monogram == "CC"  # CoCIS Connect


def test_home_explore_cards_show_live_data(client, career_week):
    from django.utils.html import escape

    from ticketing.tests.factories import connect

    dinner = career_week.dinner_event
    html = client.get(reverse("core:home")).content.decode()
    assert 'aria-labelledby="explore-heading"' in html
    assert escape(career_week.fair_event.title) in html
    # The Dinner leads the section until it ends; the Career Week card is gone (user request).
    assert "Grab your ticket." in html and escape(dinner.title) in html
    assert "Flagship programme" not in html and "Explore Career Week" not in html
    assert "See ticket prices" in html and "Ticket sales open soon" in html  # not on sale yet
    assert reverse("programme:dinner", args=[career_week.slug]) + "#tickets" in html
    connect(dinner)
    html = client.get(reverse("core:home")).content.decode()
    assert ">Grab your ticket <" in html and "Ticket sales open soon" not in html
    assert reverse("events:calendar") in html and reverse("sponsors:partners") in html


def test_home_spotlight_uses_the_instalments_flyer_and_ends_with_the_dinner(
    career_week, tmp_path, settings
):
    from datetime import timedelta

    from django.core.files.base import ContentFile
    from django.utils import timezone

    from core.home_bento import dinner_spotlight
    from core.tests.test_local_photos import jpeg
    from events.models import Flyer

    settings.MEDIA_ROOT = str(tmp_path)
    dinner = career_week.dinner_event
    for label, order in (("Tickets", 1), ("Instalments", 2)):
        f = Flyer(event=dinner, label=label, alt_text=f"{label} flyer", order=order)
        f.image.save(f"{label}.jpg", ContentFile(jpeg()), save=False)
        f.save()
    now = dinner.starts_at - timedelta(days=10, hours=1)
    s = dinner_spotlight(career_week, now)
    assert s["flyer"].alt == "Instalments flyer" and s["instalments"] and s["days"] in (10, 11)
    assert dinner_spotlight(career_week, dinner.ends_at + timedelta(minutes=1)) is None
    assert dinner_spotlight(None, timezone.now()) is None


def test_accent_button_is_darkened_until_readable():
    from core.branding import readable_fill

    fill, text = readable_fill("#ff0000")  # Makerere corporate red: 4.0:1 with white
    assert text == "#ffffff" and contrast(fill, text) >= 4.5
    assert readable_fill("#f59e0b") == ("#f59e0b", "#0f172a")


def test_seed_turns_on_makerere_colours(client):
    from core.seed import seed_site_settings

    s = seed_site_settings()
    assert s.branding_enabled and (
        s.brand_primary,
        s.brand_accent,
        s.brand_dark,
        s.brand_highlight,
    ) == ("#008642", "#c10e0e", "#0e2a1c", "#fbca54")
    s.full_clean()  # every seeded colour passes the contrast rules
    html = client.get(reverse("core:home")).content.decode()
    assert "--color-brand-700:#008642" in html and "--color-brand-900:#0e2a1c" in html
    assert "--color-feature:#c10e0e" in html and "--color-highlight:#fbca54" in html
    # The site keeps its own typeface; no University logo unless one is uploaded.
    assert "font-family" not in html.split("</style>")[0].split("<style")[-1]
    assert "<img" not in html.split("</header>")[0]


def test_highlight_colour_must_carry_dark_text():
    from core.branding import validate_highlight_colour

    validate_highlight_colour("#fbca54")
    with pytest.raises(ValidationError):
        validate_highlight_colour("#7a1f2b")


def test_light_accent_does_not_become_the_heading_colour():
    s = SiteSettings(branding_enabled=True, brand_primary="#7a1f2b", brand_accent="#f59e0b")
    css = theme_css(s)
    assert "--color-accent:#f59e0b" in css and "--color-feature" not in css


def test_header_has_no_donate_button(client, career_week):
    """User decision (Dec 2026): Donate stays on Career Week pages, quick links and footer."""
    header = client.get(reverse("core:home")).content.decode().split("</header>")[0]
    assert "Donate" not in header


def test_home_cards_show_the_dinner_face_and_the_football_gallery_photo(
    career_week, tmp_path, settings
):
    """Dinner card = the Dinner's face (first flyer); Football card = latest gallery photo."""
    from django.core.files.base import ContentFile
    from django.utils import timezone

    from archive.models import GalleryImage
    from core.home_bento import dinner_tickets
    from core.tests.test_local_photos import jpeg
    from events.models import Flyer
    from ticketing.tests.factories import connect

    settings.MEDIA_ROOT = str(tmp_path)
    dinner = career_week.dinner_event
    connect(dinner)
    f = Flyer(event=dinner, label="Tickets", alt_text="Tickets flyer", order=1)
    f.image.save("Tickets.jpg", ContentFile(jpeg()), save=False)
    f.save()
    assert dinner_tickets(career_week, timezone.now())["image"].alt == "Tickets flyer"

    photo = GalleryImage(series=career_week, alt_text="Champions poster")
    photo.image.save("champ.jpg", ContentFile(jpeg()), save=False)
    photo.save()
    from core.home_bento import _card_image

    assert _card_image(career_week.gallery_images.first()).alt == "Champions poster"
