"""Home-screen app: the manifest and the icons drawn from the badge (or the monogram)."""

from __future__ import annotations

import io

import pytest
from django.core.files.base import ContentFile
from django.urls import reverse
from PIL import Image

from core.models import SiteSettings
from core.tests.test_local_photos import jpeg

pytestmark = pytest.mark.django_db


def _size(response) -> tuple[int, int]:
    return Image.open(io.BytesIO(response.content)).size


def test_manifest_names_the_site_and_lists_icons(client):
    site = SiteSettings.load()
    r = client.get(reverse("core:manifest"))
    assert r.status_code == 200 and r["Content-Type"] == "application/manifest+json"
    data = r.json()
    assert data["name"] == data["short_name"] == site.site_name
    assert data["display"] == "standalone" and data["start_url"].startswith("/")
    assert {i["purpose"] for i in data["icons"]} == {"any", "maskable"}
    for i in data["icons"]:
        assert client.get(i["src"]).status_code == 200


def test_pages_link_the_manifest_and_touch_icon(client):
    html = client.get(reverse("core:home")).content.decode()
    assert reverse("core:manifest") in html
    assert 'rel="apple-touch-icon"' in html and reverse("core:app_icon", args=["any", 180]) in html
    assert 'name="apple-mobile-web-app-title"' in html


def test_icons_use_the_badge_when_branding_is_on(client, tmp_path, settings):
    settings.MEDIA_ROOT = str(tmp_path)
    plain = client.get(reverse("core:app_icon", args=["any", 192]))
    assert plain.status_code == 200 and _size(plain) == (192, 192)

    site = SiteSettings.load()
    site.branding_enabled = True
    site.brand_logo.save("badge.jpg", ContentFile(jpeg()), save=False)
    site.save()
    badge = client.get(reverse("core:app_icon", args=["maskable", 512]))
    assert badge.status_code == 200 and _size(badge) == (512, 512)
    assert badge.content != plain.content
    # corners stay white: the badge sits inside the safe zone
    assert Image.open(io.BytesIO(badge.content)).convert("RGB").getpixel((4, 4)) == (255, 255, 255)


@pytest.mark.parametrize("purpose,size", [("any", 64), ("other", 192)])
def test_unknown_icons_are_404(client, purpose, size):
    assert client.get(f"/icons/{purpose}-{size}.png").status_code == 404
