"""Seed step: the college's own photos, from a git-ignored folder (settings.LOCAL_PHOTOS_DIR,
default local/photos/).

They show real people, so they are never committed (spec §10 keeps seed data fictional). When
the folder has a photos.json, the seed places each photo where its "use" list says:

    slide                       home slideshow (shown first, in manifest order)
    cover:<event slug>          event cover image
    flyer:<event slug>          event flyer, shown whole (optional "order")
    hero:<series slug>          series hero image
    gallery:<event slug>        event gallery
    gallery-series:<series>     series gallery (optional "order"; default 0 = first)

and creates any past events listed under "events" (published, owned by the sample organiser).
Re-running is safe: nothing is duplicated. Without the folder this step does nothing.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile

from .models import HeroSlide


def _manifest() -> tuple[Path, dict] | None:
    folder = Path(settings.LOCAL_PHOTOS_DIR)
    path = folder / "photos.json"
    if not path.is_file():
        return None
    return folder, json.loads(path.read_text())


def _events(rows: list[dict]) -> None:
    from accounts.models import User
    from accounts.roles import Role
    from events.models import Event

    def by_role(role: Role, email: str):
        return (
            User.objects.filter(email=email).first()
            or User.objects.filter(groups__name=role).order_by("pk").first()
        )

    owner = by_role(Role.ORGANISER, "organiser@example.com")
    approver = by_role(Role.APPROVER, "approver@example.com")
    if owner is None:
        return
    for row in rows:
        starts = datetime.fromisoformat(row["starts_at"])
        Event.objects.update_or_create(
            slug=row["slug"],
            defaults={
                "title": row["title"],
                "type": row.get("type", Event.Type.OTHER),
                "starts_at": starts,
                "ends_at": datetime.fromisoformat(row.get("ends_at", row["starts_at"])),
                "venue": row.get("venue", ""),
                "summary": row.get("summary", ""),
                "body": row.get("body", row.get("summary", "")),
                "owner": owner,
                "status": Event.Status.PUBLISHED,
                "approved_by": approver,
                "published_at": starts,
            },
        )


def seed_local_photos(stdout=None) -> None:
    from archive.models import GalleryImage
    from events.models import Event, EventSeries, Flyer

    found = _manifest()
    if found is None:
        return
    folder, data = found
    _events(data.get("events", []))
    slides = 0
    local_slides: list[str] = []
    for row in data.get("photos", []):
        path = folder / row["file"]
        if not path.is_file():
            continue
        alt, caption, credit = row["alt"], row.get("caption", ""), row.get("credit", "")

        def image() -> ContentFile:
            return ContentFile(path.read_bytes(), name=row["file"])  # noqa: B023

        for use in row.get("use", []):
            kind, _, target = use.partition(":")
            if kind == "slide":
                slides += 1
                slide = HeroSlide.objects.filter(alt_text=alt).first()
                if slide is None:
                    HeroSlide.objects.create(
                        image=image(), alt_text=alt, caption=caption, credit=credit, order=slides
                    )
                elif slide.order != slides:
                    slide.order = slides
                    slide.save(update_fields=["order"])
                local_slides.append(alt)
            elif kind == "cover":
                event = Event.objects.filter(slug=target).first()
                if event and event.cover_image_alt != alt:
                    event.cover_image = image()
                    event.cover_image_alt, event.cover_image_credit = alt, credit
                    event.cover_image_credit_url = ""
                    event.save()
            elif kind == "flyer":
                event = Event.objects.filter(slug=target).first()
                if event is None:
                    continue
                flyer = Flyer.objects.filter(event=event, image__contains=path.stem).first()
                flyer = flyer or Flyer.objects.filter(event=event, alt_text=alt).first()
                if flyer is None:
                    Flyer.objects.create(
                        event=event, image=image(), alt_text=alt, order=row.get("order", 0)
                    )
                else:
                    flyer.alt_text, flyer.order = alt, row.get("order", 0)
                    flyer.save()
            elif kind == "hero":
                series = EventSeries.objects.filter(slug=target).first()
                if series and series.hero_image_alt != alt:
                    series.hero_image = image()
                    series.hero_image_alt, series.hero_image_credit = alt, credit
                    series.hero_image_credit_url = ""
                    series.save()
            elif kind in ("gallery", "gallery-series"):
                model = Event if kind == "gallery" else EventSeries
                owner = model.objects.filter(slug=target).first()
                if owner is None:
                    continue
                key = "event" if kind == "gallery" else "series"
                order = row.get("order", 0)  # 0 = before the Commons photos
                photo = GalleryImage.objects.filter(**{key: owner}, alt_text=alt).first()
                if photo is None:
                    GalleryImage.objects.create(
                        image=image(),
                        alt_text=alt,
                        caption=caption,
                        credit=credit,
                        order=order,
                        **{key: owner},
                    )
                elif photo.order != order:
                    photo.order = order
                    photo.save(update_fields=["order"])
    # Own photos lead the slideshow: the others follow.
    for s in HeroSlide.objects.filter(order__lt=100).exclude(alt_text__in=local_slides):
        s.order += 100
        s.save(update_fields=["order"])
    if stdout:
        stdout.write(f"  Own photos from {folder}: {len(data.get('photos', []))} placed")
