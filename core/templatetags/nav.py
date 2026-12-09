"""{% load nav %}: is_section marks the nav link of the section the visitor is in."""

from __future__ import annotations

from django import template

register = template.Library()


@register.filter
def is_section(path: str, prefix: str) -> bool:
    """'/' matches only the home page; any other prefix matches itself and the pages below."""
    if not prefix:
        return False
    if prefix == "/":
        return path == "/"
    return path.startswith(prefix)
