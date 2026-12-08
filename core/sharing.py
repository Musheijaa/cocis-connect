"""Share links and absolute URLs (FR-04). Pure functions, so templates stay logic-free."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote, urlencode

from django.conf import settings


def absolute_url(path_or_url: str) -> str:
    if not path_or_url:
        return ""
    if path_or_url.startswith(("http://", "https://")):
        return path_or_url
    return settings.SITE_URL + (path_or_url if path_or_url.startswith("/") else "/" + path_or_url)


@dataclass(frozen=True)
class ShareLinks:
    url: str
    whatsapp: str
    x: str
    linkedin: str


def share_links(path: str, text: str) -> ShareLinks:
    url = absolute_url(path)
    return ShareLinks(
        url=url,
        whatsapp="https://wa.me/?" + urlencode({"text": f"{text} {url}"}, quote_via=quote),
        x="https://twitter.com/intent/tweet?"
        + urlencode({"text": text, "url": url}, quote_via=quote),
        linkedin="https://www.linkedin.com/sharing/share-offsite/?"
        + urlencode({"url": url}, quote_via=quote),
    )


def og_context(
    title: str, description: str, image_url: str = "", og_type: str = "website"
) -> dict[str, str]:
    """Context keys read by core/partials/og.html."""
    return {
        "og_title": title,
        "og_description": description,
        "og_image": absolute_url(image_url) if image_url else "",
        "og_type": og_type,
    }
