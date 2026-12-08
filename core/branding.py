"""Theme colours (NFR-07). The site is neutral by default; with branding on, the College's
colours from SiteSettings replace the brand palette through CSS custom properties, so no
CSS rebuild is needed. Shades are mixed from one base colour; contrast is checked (NFR-03)."""

from __future__ import annotations

import re

from django.core.exceptions import ValidationError
from django.utils.safestring import mark_safe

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


INK = "#0f172a"


def validate_highlight_colour(value: str) -> None:
    validate_hex_colour(value)
    if value and contrast(value, INK) < 4.5:
        raise ValidationError(
            f"Dark text on {value} is hard to read (contrast {contrast(value, INK):.1f}:1; "
            "WCAG AA needs 4.5:1). Choose a lighter colour."
        )


def palette(primary: str, accent: str = "") -> dict[str, str]:
    colours = {f"brand-{name}": mix(primary, target, w) for name, (target, w) in SHADES.items()}
    if accent:
        colours["accent"] = accent
    return colours


def readable_fill(colour: str) -> tuple[str, str]:
    """(fill, text) for a button in `colour`: white or ink text, whichever reads better; if
    neither reaches 4.5:1, darken the fill until white text does."""
    ink = "#0f172a"
    if contrast(colour, ink) >= 4.5 and contrast(colour, ink) >= contrast(colour, "#ffffff"):
        return colour, ink
    fill = colour
    step = 0.0
    while contrast(fill, "#ffffff") < 4.5 and step < 1:
        step += 0.04
        fill = mix(colour, BLACK, step)
    return fill, "#ffffff"


BRAND_FONT = '"Book Antiqua", Palatino, "Palatino Linotype", Georgia, serif'


def theme_css(site_settings) -> str:
    """CSS overriding the neutral palette, or '' when branding is off."""
    if not site_settings.branding_enabled:
        return ""
    colours: dict[str, str] = {}
    if site_settings.brand_primary and HEX_RE.match(site_settings.brand_primary):
        colours.update(palette(site_settings.brand_primary))
    if site_settings.brand_dark and HEX_RE.match(site_settings.brand_dark):
        colours["brand-900"] = site_settings.brand_dark
    if site_settings.brand_accent and HEX_RE.match(site_settings.brand_accent):
        fill, text = readable_fill(site_settings.brand_accent)
        colours.update(
            {"accent": site_settings.brand_accent, "accent-button": fill, "on-accent": text}
        )
        if text == "#ffffff":
            # A dark accent (e.g. Makerere red) also carries headings, date boxes and tags.
            colours["feature"] = fill
    if site_settings.brand_highlight and HEX_RE.match(site_settings.brand_highlight):
        colours["highlight"] = site_settings.brand_highlight
    rules = []
    if colours:
        rules.append(":root{" + ";".join(f"--color-{k}:{v}" for k, v in colours.items()) + "}")
    # University name typeface from the Makerere branding guidelines (system fonts only).
    rules.append(f".brand-name{{font-family:{BRAND_FONT}}}")
    # Safe: built only from validated #RRGGBB values and constants above.
    return mark_safe("".join(rules))  # noqa: S308
