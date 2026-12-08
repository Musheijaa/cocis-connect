from .models import SiteSettings

# Makerere University look (user decisions, PLAN.md §8): colours sampled from screenshots of
# www.mak.ac.ug (Dec 2026). Header green #00a651 is deepened to #008642 so white text meets
# WCAG AA (4.5:1); heading red #c10e0e, Donate yellow #fbca54 and footer grey #3f434b are
# used as sampled. No University logo (needs Public Relations Office approval).
MAKERERE_THEME = {
    "branding_enabled": True,
    "brand_primary": "#008642",
    "brand_accent": "#c10e0e",
    "brand_dark": "#3f434b",
    "brand_highlight": "#fbca54",
}


def seed_site_settings(stdout=None) -> SiteSettings:
    site = SiteSettings.load()
    for field, value in MAKERERE_THEME.items():
        setattr(site, field, value)
    site.save()
    if stdout:
        stdout.write("  Makerere colours on (branding enabled)")
    return site
