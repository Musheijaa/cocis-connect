"""Structured data (JSON-LD) so search engines show the site's name and link to it."""

from __future__ import annotations

import json
from typing import Any

from django import template
from django.conf import settings
from django.utils.safestring import SafeString, mark_safe

register = template.Library()


@register.simple_tag
def website_json_ld(site_settings: Any) -> SafeString:
    """schema.org WebSite + Organization for the home page; the name is the one search
    engines show for the site, the alternate names are what people type."""
    name = site_settings.site_name
    url = settings.SITE_URL + "/"
    data = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebSite",
                "name": name,
                "alternateName": ["CoCIS Connect", "CoCIS Events Hub", "cocisconnect"],
                "url": url,
                "description": site_settings.tagline,
            },
            {"@type": "Organization", "name": name, "url": url},
        ],
    }
    text = json.dumps(data).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return mark_safe(f'<script type="application/ld+json">{text}</script>')  # noqa: S308
