"""Money formatting: UGX, whole numbers, comma thousands (spec §2)."""

from __future__ import annotations

from django import template

register = template.Library()


def format_ugx(amount: int | None, prefix: bool = True) -> str:
    if amount is None or amount == "":
        return ""
    value = f"{int(amount):,}"
    return f"UGX {value}" if prefix else value


@register.filter(name="ugx")
def ugx(amount: int | None) -> str:
    """{{ 41790500|ugx }} -> 'UGX 41,790,500'"""
    return format_ugx(amount)


@register.filter(name="ugx_plain")
def ugx_plain(amount: int | None) -> str:
    """{{ 41790500|ugx_plain }} -> '41,790,500'"""
    return format_ugx(amount, prefix=False)
