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
    news:<announcement-title>   photo of a news item (the title slugified, e.g. news:pitching-slots-announced)

and creates any past events listed under "events" (published, owned by the sample organiser).
Re-running is safe: nothing is duplicated, and a photo whose file has changed (e.g. a
better-quality original) replaces the stored copy. Without the folder this step does nothing.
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


def has_own_photos() -> bool:
    """The college's own photos are present: then the seed uses only them (user decision,
    Dec 2026) and the Wikimedia Commons photos are not used anywhere."""
    return _manifest() is not None


COMMONS = "Wikimedia Commons"


def remove_commons_photos() -> int:
    """Take every Wikimedia Commons photo off the site (slides, covers, heroes, galleries)."""
    from archive.models import GalleryImage
    from events.models import Event, EventSeries

    removed = HeroSlide.objects.filter(credit__contains=COMMONS).delete()[0]
    removed += GalleryImage.objects.filter(credit__contains=COMMONS).delete()[0]
    for event in Event.objects.filter(cover_image_credit__contains=COMMONS):
        event.cover_image = ""
        event.cover_image_alt = event.cover_image_credit = event.cover_image_credit_url = ""
        event.save()
        removed += 1
    for series in EventSeries.objects.filter(hero_image_credit__contains=COMMONS):
        series.hero_image = ""
        series.hero_image_alt = series.hero_image_credit = series.hero_image_credit_url = ""
        series.save()
        removed += 1
    return removed


def _events(rows: list[dict]) -> None:
    from accounts.models import User
    from accounts.roles import Role
    from events.models import Event

    def by_role(role: Role, email: str):
        return (
            User.objects.filter(email=email).first()
            or User.objects.filter(groups__name=role).order_by("pk").first()
        )

    owner = by_role(Role.TREASURER, "treasurer@example.com") or by_role(
        Role.ORGANISER, "organiser@example.com"
    )
    approver = User.objects.filter(email="superadmin@example.com").first() or by_role(
        Role.APPROVER, "approver@example.com"
    )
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

        def changed(stored) -> bool:
            """True when the file in the folder differs from the stored copy (e.g. a sharper
            original replaced a WhatsApp copy), so the new one is uploaded."""
            try:
                return not stored or stored.size != path.stat().st_size  # noqa: B023
            except (OSError, ValueError):
                return True

        for use in row.get("use", []):
            kind, _, target = use.partition(":")
            if kind == "slide":
                slides += 1
                slide = HeroSlide.objects.filter(alt_text=alt).first()
                if slide is None:
                    HeroSlide.objects.create(
                        image=image(), alt_text=alt, caption=caption, credit=credit, order=slides
                    )
                else:
                    if changed(slide.image):
                        slide.image = image()
                    slide.order, slide.caption = slides, caption
                    slide.save()
                local_slides.append(alt)
            elif kind == "cover":
                event = Event.objects.filter(slug=target).first()
                if event and (event.cover_image_alt != alt or changed(event.cover_image)):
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
                label, order = row.get("label", ""), row.get("order", 0)
                if flyer is None:
                    Flyer.objects.create(
                        event=event, image=image(), alt_text=alt, label=label, order=order
                    )
                else:
                    if changed(flyer.image):
                        flyer.image = image()
                    flyer.alt_text, flyer.label, flyer.order = alt, label, order
                    flyer.save()
            elif kind == "hero":
                series = EventSeries.objects.filter(slug=target).first()
                if series and (series.hero_image_alt != alt or changed(series.hero_image)):
                    series.hero_image = image()
                    series.hero_image_alt, series.hero_image_credit = alt, credit
                    series.hero_image_credit_url = ""
                    series.save()
            elif kind == "news":
                # news:<slugified announcement title>
                from django.utils.text import slugify

                from events.models import Announcement

                for item in Announcement.objects.all():
                    if slugify(item.title) == target and (
                        item.image_alt != alt or changed(item.image)
                    ):
                        item.image, item.image_alt = image(), alt
                        item.save()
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
                else:
                    if changed(photo.image):
                        photo.image = image()
                    photo.order, photo.caption = order, caption
                    photo.save()
    # Own photos lead the slideshow: the others follow.
    for s in HeroSlide.objects.filter(order__lt=100).exclude(alt_text__in=local_slides):
        s.order += 100
        s.save(update_fields=["order"])
    if stdout:
        stdout.write(f"  Own photos from {folder}: {len(data.get('photos', []))} placed")
