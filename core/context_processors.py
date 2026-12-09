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
        "football_url": _football_url(),
        "header_cta": _header_cta(site_settings),
    }


def _header_cta(site_settings: SiteSettings) -> dict[str, str]:
    """Design system: one call to action at the right of the nav bar. Buy tickets for the next
    event of the featured series with tickets on sale (CW-06), else browse events."""
    from django.urls import reverse
    from django.utils import timezone

    from programme.context import next_ticketed_event

    featured = site_settings.featured
    event = next_ticketed_event(featured, timezone.now()) if featured else None
    if event is not None:
        return {"label": "Buy tickets", "url": reverse("tickets:buy", args=[event.slug])}
    return {"label": "Browse events", "url": reverse("events:calendar")}


def _football_url() -> str:
    from football.models import Tournament

    t = Tournament.objects.filter(is_published=True).only("year").first()
    return t.get_absolute_url() if t else ""
