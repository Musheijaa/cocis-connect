from .models import SiteSettings

# Makerere University colours (user decision, PLAN.md §8). Source: Makerere DICTS web
# publishing guidelines (corporate red #ff0000, green #009900, black #000000). The green is
# deepened to #007a00 so white text on it meets WCAG AA (4.5:1); the red stays exact for
# stripes and is darkened automatically where it is a button fill. No University logo.
MAKERERE_THEME = {
    "branding_enabled": True,
    "brand_primary": "#007a00",
    "brand_accent": "#ff0000",
    "brand_dark": "#000000",
}


def seed_site_settings(stdout=None) -> SiteSettings:
    site = SiteSettings.load()
    for field, value in MAKERERE_THEME.items():
        setattr(site, field, value)
    site.save()
    if stdout:
        stdout.write("  Makerere colours on (branding enabled)")
    return site
