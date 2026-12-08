from typing import Any

from django.conf import settings
from django.http import HttpRequest

from accounts.roles import is_committee

from .branding import theme_css
from .models import SiteSettings


def site(request: HttpRequest) -> dict[str, Any]:
    site_settings = SiteSettings.load()
    return {
        "site_settings": site_settings,
        "theme_css": theme_css(site_settings),
        "site_url": settings.SITE_URL,
        "user_is_committee": is_committee(request.user),
    }
