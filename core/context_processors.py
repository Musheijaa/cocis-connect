from typing import Any

from django.conf import settings
from django.http import HttpRequest

from accounts.roles import is_committee

from .models import SiteSettings


def site(request: HttpRequest) -> dict[str, Any]:
    return {
        "site_settings": SiteSettings.load(),
        "site_url": settings.SITE_URL,
        "user_is_committee": is_committee(request.user),
    }
