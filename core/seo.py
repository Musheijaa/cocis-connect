"""Search-engine files: robots.txt and sitemap.xml, both on the public address (SITE_URL)."""

from __future__ import annotations

from xml.sax.saxutils import escape

from django.conf import settings
from django.db.models import Exists, OuterRef
from django.http import Http404, HttpRequest, HttpResponse
from django.urls import reverse
from django.views.decorators.cache import cache_page
from django.views.decorators.http import require_GET

from events.models import Event, EventSeries

# Areas with no public content, or personal data, are kept out of search results.
DISALLOW = ("/manage/", "/admin/", "/accounts/", "/search/")


@require_GET
def robots_txt(request: HttpRequest) -> HttpResponse:
    lines = ["User-agent: *", *(f"Disallow: {p}" for p in DISALLOW), ""]
    lines.append(f"Sitemap: {settings.SITE_URL}{reverse('core:sitemap')}")
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain")


def sitemap_paths() -> list[str]:
    """Public pages worth indexing: the main pages, every published event and its series."""
    paths = [
        reverse("core:home"),
        reverse("events:calendar"),
        reverse("core:about"),
        reverse("sponsors:partners"),
    ]
    series = EventSeries.objects.filter(
        Exists(Event.objects.published().filter(series=OuterRef("pk")))
    )
    paths += [s.get_absolute_url() for s in series]
    paths += [e.get_absolute_url() for e in Event.objects.published().order_by("-starts_at")]
    return list(dict.fromkeys(paths))


@require_GET
@cache_page(60 * 60)
def sitemap_xml(request: HttpRequest) -> HttpResponse:
    urls = "".join(
        f"<url><loc>{escape(settings.SITE_URL + p)}</loc></url>" for p in sitemap_paths()
    )
    body = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'
    )
    return HttpResponse(body, content_type="application/xml")


@require_GET
def indexnow_key(request: HttpRequest, key: str) -> HttpResponse:
    """The IndexNow key file (https://www.indexnow.org): proves to Bing and other search engines
    that submissions for this site come from its owner. The key is public, not a secret."""
    if not settings.INDEXNOW_KEY or key != settings.INDEXNOW_KEY:
        raise Http404
    return HttpResponse(key, content_type="text/plain")
