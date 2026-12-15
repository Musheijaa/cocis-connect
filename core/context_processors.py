from typing import Any

from django.conf import settings
from django.http import HttpRequest

from accounts.roles import is_committee

from .app_icons import theme_colour
from .branding import theme_css
from .models import SiteSettings


def site(request: HttpRequest) -> dict[str, Any]:
    site_settings = SiteSettings.load()
    return {
        "site_settings": site_settings,
        "theme_css": theme_css(site_settings),
        "app_theme_colour": theme_colour(site_settings),
        "site_url": settings.SITE_URL,
        "google_site_verification": settings.GOOGLE_SITE_VERIFICATION,
        "bing_site_verification": settings.BING_SITE_VERIFICATION,
        "admin_url": settings.ADMIN_SITE_URL or settings.SITE_URL,
        "user_is_committee": is_committee(request.user),
        "football_url": _football_url(),
        "ticketing_partner": settings.TICKETING_PARTNER_NAME,
    }


def _football_url() -> str:
    from football.models import Tournament

    t = Tournament.objects.filter(is_published=True).only("year").first()
    return t.get_absolute_url() if t else ""
