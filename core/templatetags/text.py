"""Small text filters for long-form copy."""

from __future__ import annotations

import re

from django import template

register = template.Library()


@register.filter
def first_paragraph(text: str) -> str:
    """The text up to the first blank line: a teaser that never stops mid-sentence."""
    return re.split(r"\n\s*\n", (text or "").strip(), maxsplit=1)[0]
