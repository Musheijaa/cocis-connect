"""Seed for Milestone 8: RSVPs, a pinned announcement and gallery photos.
Gallery photos are credited Makerere photos from Wikimedia Commons (CC BY-SA)."""

from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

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
    from core.local_photos import has_own_photos
    from core.seed import photo_credits, photo_file

    if has_own_photos():  # the college's own photos only; no Commons galleries
        return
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


# Pinned notices for the home page notice board: (event slug, days ago, title, body).
NEWS = [
    (
        "career-fair-2027",
        1,
        "Project submissions are open",
        "Finalist teams can now submit their projects for the Career Fair showcase. Sign in, add "
        "your summary, a photo and a demo link. The organisers review every entry before it "
        "goes live.",
    ),
    (
        "finalists-dinner-2027",
        2,
        "Dinner tickets: pay in installments",
        "Single, Couple and Alumni tickets are on sale. Pay a deposit to hold your seat and clear "
        "the balance before the deadline. Your e-ticket arrives once you have paid in full.",
    ),
    (
        "career-fair-2027",
        4,
        "Pitching slots announced",
        "Four teams will pitch to a panel of industry judges on Fair day. Check the pitching "
        "schedule on the Career Fair page for your room and time.",
    ),
    (
        "football-tournament-2026",
        5,
        "Knockout stage this weekend",
        "The group stage is done. Semi-finals kick off on Friday at the Freedom Square pitch. "
        "Come and support your programme.",
    ),
    (
        "finalists-dinner-2027",
        8,
        "Award nominations close soon",
        "Nominate a classmate for the Innovation Award or the Class Leadership Award. The "
        "awards committee publishes nominees in March.",
    ),
    (
        "ai-careers-tech-talk",
        10,
        "Speakers confirmed for the AI careers talk",
        "Three engineers working in machine learning will share how they got their first roles, "
        "with time for questions at the end.",
    ),
]


def seed_news() -> None:
    from datetime import timedelta

    from django.utils import timezone

    now = timezone.now()
    for slug, days_ago, title, body in NEWS:
        event = Event.objects.filter(slug=slug).first()
        if event is None:
            continue
        Announcement.objects.update_or_create(
            event=event,
            title=title,
            defaults={"body": body, "pinned": True, "published_at": now - timedelta(days=days_ago)},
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
    if talk:
        Announcement.objects.update_or_create(
            event=talk,
            title="Bring a laptop (sample)",
            defaults={
                "body": "There's a short hands-on part. Laptops are optional but helpful.",
                "pinned": True,
                "published_at": timezone.now() - timedelta(days=12),
            },
        )
    seed_news()
    if social is not None:
        seed_gallery(event=social, files=FRESHERS_PHOTOS)
    tournament = EventSeries.objects.filter(slug="football-2026").first()
    if tournament is not None:
        seed_gallery(series=tournament, files=FOOTBALL_PHOTOS)
    if stdout:
        stdout.write(f"  Archive: RSVPs on 2 events, {len(NEWS) + 1} pinned announcements")
