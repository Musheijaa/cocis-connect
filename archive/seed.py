"""Seed for Milestone 8: RSVPs, a pinned announcement and gallery photos.
Gallery photos are credited Makerere photos from Wikimedia Commons (CC BY-SA)."""

from __future__ import annotations

from events.models import RSVP, Announcement, Event, EventSeries

from .models import GalleryImage

PEOPLE = [
    ("Achieng Mercy", "mercy.achieng@example.com"),
    ("Byaruhanga Tom", "tom.byaruhanga@example.com"),
    ("Nansubuga Lydia", "lydia.nansubuga@example.com"),
    ("Opio Daniel", "daniel.opio@example.com"),
]


# Makerere photos from Wikimedia Commons (CC BY-SA), credited; see core/seed_photos/.
FRESHERS_PHOTOS = [
    "makerere-university-graduation-2024-01.jpg",
    "volley-ball-game-going-on-at-makerere-university-sports-grou.jpg",
    "college-of-humanities-and-social-sciences-arts-quadrangle.jpg",
    "makerere-university-campus-entrance-road.jpg",
]
FOOTBALL_PHOTOS = [
    "football-match-at-makerere-university-play-ground.jpg",
    "sports-at-makerere-university.jpg",
    "jogging-at-makerere-university-sports-grounds.jpg",
]


def seed_gallery(files: list[str], **owner) -> None:
    from core.seed import photo_credits, photo_file

    photos = GalleryImage.objects.filter(**owner)
    photos.filter(caption__startswith="Sample photo").delete()  # old generated placeholders
    if photos.exists():
        return
    credits = photo_credits()
    for order, name in enumerate(files, start=1):
        c = credits[name]
        GalleryImage.objects.create(
            image=photo_file(name),
            alt_text=c["alt"],
            caption=c["caption"],
            credit=c["credit"],
            credit_url=c["page"],
            order=order,
            **owner,
        )


def seed_archive(stdout=None) -> None:
    talk = Event.objects.filter(slug="ai-careers-tech-talk").first()
    social = Event.objects.filter(slug="freshers-social-2026").first()
    for event, attended in ((talk, False), (social, True)):
        if event is None:
            continue
        for name, email in PEOPLE:
            RSVP.objects.get_or_create(
                event=event, email=email, defaults={"name": name, "attended": attended}
            )
    if talk and not talk.announcements.exists():
        Announcement.objects.create(
            event=talk,
            title="Bring a laptop (sample)",
            body="There's a short hands-on part. Laptops are optional but helpful.",
            pinned=True,
        )
    if social is not None:
        seed_gallery(event=social, files=FRESHERS_PHOTOS)
    tournament = EventSeries.objects.filter(slug="football-2026").first()
    if tournament is not None:
        seed_gallery(series=tournament, files=FOOTBALL_PHOTOS)
    if stdout:
        stdout.write(
            "  Archive: RSVPs on 2 events, 1 pinned announcement, Makerere photos in the "
            "Freshers' Social and Football 2026 galleries"
        )
