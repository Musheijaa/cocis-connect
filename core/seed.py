from __future__ import annotations

import json
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile

from .models import HeroSlide, SiteSettings

# Makerere University look (user decisions, PLAN.md §8): colours sampled from screenshots of
# www.mak.ac.ug (Dec 2026). Header green #00a651 is deepened to #008642 so white text meets
# WCAG AA (4.5:1); red #c10e0e and yellow #fbca54 are used as sampled. The dark colour is
# our own deep green-black (header, footer), so the site isn't a copy of mak.ac.ug.
MAKERERE_THEME = {
    "branding_enabled": True,
    "brand_primary": "#008642",
    "brand_accent": "#c10e0e",
    "brand_dark": "#0e2a1c",
    "brand_highlight": "#fbca54",
}


# The University badge is never committed to the repo (spec §10: no real logos). Put the
# official file at local/brand/badge.png (git-ignored) or set BRAND_LOGO_FILE, then re-seed.
BADGE_ALT = "Makerere University badge"


def seed_site_settings(stdout=None) -> SiteSettings:
    site = SiteSettings.load()
    for field, value in MAKERERE_THEME.items():
        setattr(site, field, value)
    badge = Path(settings.BRAND_LOGO_FILE)
    if badge.is_file() and not site.brand_logo:
        site.brand_logo.save(
            f"badge{badge.suffix.lower()}", ContentFile(badge.read_bytes()), save=False
        )
        site.brand_logo_alt = BADGE_ALT
    site.save()
    if stdout:
        stdout.write("  Makerere colours on (branding enabled)")
        stdout.write(
            "  Badge: " + ("shown" if site.brand_logo else f"not found at {badge} (optional)")
        )
    return site


# Photos of Makerere University from Wikimedia Commons (CC BY-SA), stored in
# core/seed_photos/ with their credits. Alt text describes what is really in each photo.
PHOTO_DIR = Path(__file__).resolve().parent / "seed_photos"
SLIDE_FILES = [
    "new-refurbished-ivory-tower-at-makerere-university.jpg",
    "makerere-university-graduation-2024-20.jpg",
    "trying-to-upload-article-at-luganda-wikipedia-convent-2015.jpg",
    "football-game-at-makerere-university-football-ground.jpg",
    "central-teaching-facility-makerere.jpg",
    "makerere-university-graduation-2024-15.jpg",
    "basketball-game-at-makerere-university.jpg",
    "makerere-university-graduation-2024-01.jpg",
    "convent-1.jpg",
    "college-of-humanities-and-social-sciences-arts-quadrangle.jpg",
    "volley-ball-game-going-on-at-makerere-university-sports-grou.jpg",
    "makerere-university-graduation-2024-30.jpg",
    "football-match-at-makerere-university-play-ground.jpg",
    "makerere-university-campus-entrance-road.jpg",
    "sports-at-makerere-university.jpg",
    "jogging-at-makerere-university-sports-grounds.jpg",
]
EVENT_COVERS = {
    "career-fair-2027": "trying-to-upload-article-at-luganda-wikipedia-convent-2015.jpg",
    "finalists-dinner-2027": "makerere-university-graduation-2024-15.jpg",
    "football-tournament-2026": "football-game-at-makerere-university-football-ground.jpg",
    "ai-careers-tech-talk": "convent-1.jpg",
    "freshers-social-2026": "makerere-university-graduation-2024-30.jpg",
}
SERIES_HEROES = {"career-week-2027": "central-teaching-facility-makerere.jpg"}


def photo_credits() -> dict[str, dict[str, str]]:
    credits = json.loads((PHOTO_DIR / "credits.json").read_text())
    for c in credits:
        c["credit"] = f"Photo: {c['author']}, {c['license']}, via Wikimedia Commons"
    return {c["file"]: c for c in credits}


def photo_file(name: str) -> ContentFile:
    return ContentFile((PHOTO_DIR / name).read_bytes(), name=name)


def seed_photos(stdout=None) -> None:
    from .local_photos import has_own_photos, remove_commons_photos

    if has_own_photos():
        removed = remove_commons_photos()
        if stdout:
            stdout.write(f"  Photos: own photos only; {removed} Wikimedia photo uses removed")
        return
    from events.models import Event, EventSeries

    credits = photo_credits()
    # Earlier dev databases had generated placeholder slides; swap them for the photos.
    HeroSlide.objects.filter(caption__endswith="(sample photo)").delete()
    # Every photo is a slide; ones added to SLIDE_FILES later are added to existing databases.
    new_db = not HeroSlide.objects.exists()
    for order, name in enumerate(SLIDE_FILES, start=1):
        c = credits[name]
        if new_db or not HeroSlide.objects.filter(alt_text=c["alt"]).exists():
            HeroSlide.objects.create(
                image=photo_file(name),
                alt_text=c["alt"],
                caption=c["caption"],
                credit=c["credit"],
                credit_url=c["page"],
                order=order,
            )
    for slug, name in EVENT_COVERS.items():
        event = Event.objects.filter(slug=slug, cover_image="").first()
        if event is not None:
            c = credits[name]
            event.cover_image = photo_file(name)
            event.cover_image_alt, event.cover_image_credit = c["alt"], c["credit"]
            event.cover_image_credit_url = c["page"]
            event.save()
    for slug, name in SERIES_HEROES.items():
        series = EventSeries.objects.filter(slug=slug, hero_image="").first()
        if series is not None:
            c = credits[name]
            series.hero_image = photo_file(name)
            series.hero_image_alt, series.hero_image_credit = c["alt"], c["credit"]
            series.hero_image_credit_url = c["page"]
            series.save()
    if stdout:
        stdout.write(
            f"  Photos: {HeroSlide.objects.count()} slides, event covers and series hero "
            "(Makerere photos, CC BY-SA, credited at /photo-credits/)"
        )
