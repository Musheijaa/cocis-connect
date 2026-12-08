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
    assert s.monogram == "CE"


def test_home_quick_links(client, career_week):
    html = client.get(reverse("core:home")).content.decode()
    assert 'aria-label="Quick links"' in html
    for label in ("Events calendar", "Buy tickets", "Partners", "Donate"):
        assert f"<span>{label}</span>" in html
    assert reverse("tickets:buy", args=[career_week.dinner_event.slug]) in html
