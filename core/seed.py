from .models import SiteSettings


def seed_site_settings(stdout=None) -> SiteSettings:
    return SiteSettings.load()
