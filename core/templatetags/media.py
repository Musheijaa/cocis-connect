from __future__ import annotations

from typing import Any

from django import template
from django.utils.html import format_html, format_html_join

register = template.Library()


@register.simple_tag
def picture(
    image: Any,
    renditions: dict[str, str] | None,
    alt: str,
    sizes: str = "100vw",
    css: str = "",
    eager: bool = False,
    width: int | None = None,
    height: int | None = None,
    deferred: bool = False,
) -> str:
    """<img> with a WebP srcset when renditions exist; lazy-loaded unless eager."""
    if not image:
        return ""
    storage = image.storage
    attrs: list[tuple[str, Any]] = [("src", image.url), ("alt", alt or "")]
    if renditions:
        srcset = ", ".join(
            f"{storage.url(name)} {w}w"
            for w, name in sorted(renditions.items(), key=lambda kv: int(kv[0]))
        )
        smallest = min(renditions, key=int)
        attrs = [
            ("src", storage.url(renditions[smallest])),
            ("srcset", srcset),
            ("sizes", sizes),
            ("alt", alt or ""),
        ]
    if css:
        attrs.append(("class", css))
    if width and height:
        attrs += [("width", width), ("height", height)]
    attrs += [("decoding", "async")]
    if deferred:
        # Slideshow: the script fills src/srcset just before the slide is shown.
        attrs = [(f"data-{k}" if k in ("src", "srcset") else k, v) for k, v in attrs]
    attrs += [("fetchpriority", "high")] if eager else [("loading", "lazy")]
    return format_html("<img {}>", format_html_join(" ", '{}="{}"', attrs))
