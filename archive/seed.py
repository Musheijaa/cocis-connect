"""Seed for Milestone 8: RSVPs, a pinned announcement and placeholder gallery photos.
Photos are generated plain-colour placeholders (no real people, places or logos)."""

from __future__ import annotations

import io

from django.core.files.base import ContentFile
from PIL import Image, ImageDraw

from events.models import RSVP, Announcement, Event

from .models import GalleryImage

PEOPLE = [
    ("Achieng Mercy", "mercy.achieng@example.com"),
    ("Byaruhanga Tom", "tom.byaruhanga@example.com"),
    ("Nansubuga Lydia", "lydia.nansubuga@example.com"),
    ("Opio Daniel", "daniel.opio@example.com"),
]
COLOURS = ["#1d4ed8", "#047857", "#b45309", "#7c3aed"]


def placeholder(label: str, colour: str) -> ContentFile:
    image = Image.new("RGB", (1200, 900), colour)
    ImageDraw.Draw(image).text((60, 60), label, fill="white", font_size=72)
    buf = io.BytesIO()
    image.save(buf, "JPEG", quality=80)
    return ContentFile(buf.getvalue(), name="sample.jpg")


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
    if social and not GalleryImage.objects.filter(event=social).exists():
        for i, colour in enumerate(COLOURS, start=1):
            GalleryImage.objects.create(
                event=social,
                image=placeholder(f"Sample photo {i}", colour),
                alt_text=f"Placeholder sample photo {i} (plain colour)",
                caption=f"Sample photo {i}",
                order=i,
            )
    if stdout:
        stdout.write("  Archive: RSVPs on 2 events, 1 pinned announcement, 4 placeholder photos")
