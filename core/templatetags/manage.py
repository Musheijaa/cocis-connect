"""Admin layout helpers: {% manage_nav as nav %} builds the sidebar for the current user."""

from __future__ import annotations

from typing import Any

from django import template

register = template.Library()


@register.simple_tag(takes_context=True)
def manage_nav(context: dict[str, Any]) -> list:
    from core.manage_nav import build_nav

    request = context.get("request")
    if request is None or not request.user.is_authenticated:
        return []
    return build_nav(request)
