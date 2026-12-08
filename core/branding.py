"""Theme colours (NFR-07). The site is neutral by default; with branding on, the College's
colours from SiteSettings replace the brand palette through CSS custom properties, so no
CSS rebuild is needed. Shades are mixed from one base colour; contrast is checked (NFR-03)."""

from __future__ import annotations

import re

from django.core.exceptions import ValidationError

HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)

# shade name -> (mix target, weight of the target)
SHADES = {
    "50": (WHITE, 0.93),
    "100": (WHITE, 0.82),
    "200": (WHITE, 0.65),
    "600": (WHITE, 0.12),
    "700": (WHITE, 0.0),
    "800": (BLACK, 0.18),
    "900": (BLACK, 0.38),
}


def _rgb(hex_colour: str) -> tuple[int, int, int]:
    h = hex_colour.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _hex(rgb: tuple[float, float, float]) -> str:
    return "#" + "".join(f"{round(c):02x}" for c in rgb)


def mix(colour: str, target: tuple[int, int, int], weight: float) -> str:
    base = _rgb(colour)
    return _hex(tuple(b + (t - b) * weight for b, t in zip(base, target, strict=True)))


def _luminance(colour: str) -> float:
    def channel(c: int) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(c) for c in _rgb(colour))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def validate_hex_colour(value: str) -> None:
    if value and not HEX_RE.match(value):
        raise ValidationError("Use the form #RRGGBB, e.g. #7a1f2b.")


def validate_brand_colour(value: str) -> None:
    validate_hex_colour(value)
    if value and contrast(value, "#ffffff") < 4.5:
        raise ValidationError(
            f"White text on {value} is hard to read (contrast {contrast(value, '#ffffff'):.1f}:1; "
            "WCAG AA needs 4.5:1). Choose a darker colour."
        )


def palette(primary: str, accent: str = "") -> dict[str, str]:
    colours = {f"brand-{name}": mix(primary, target, w) for name, (target, w) in SHADES.items()}
    if accent:
        colours["accent"] = accent
    return colours


def theme_css(site_settings) -> str:
    """CSS overriding the neutral palette, or '' when branding is off or no colours are set."""
    if not site_settings.branding_enabled:
        return ""
    colours: dict[str, str] = {}
    if site_settings.brand_primary and HEX_RE.match(site_settings.brand_primary):
        colours.update(palette(site_settings.brand_primary))
    if site_settings.brand_accent and HEX_RE.match(site_settings.brand_accent):
        colours["accent"] = site_settings.brand_accent
    if not colours:
        return ""
    return ":root{" + ";".join(f"--color-{k}:{v}" for k, v in colours.items()) + "}"
