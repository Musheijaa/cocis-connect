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


@register.filter
def audit_area(action: str) -> str:
    """'football.full_time' -> 'football': colours the activity feed dot."""
    return action.split(".", 1)[0]


@register.filter
def audit_label(action: str) -> str:
    """'payment_notice.reported' -> 'Payment notice reported' for the activity feed."""
    words = action.replace(".", " ").replace("_", " ").split()
    return " ".join(words).capitalize() if words else ""
