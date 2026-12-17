"""Site images (Super-admin): one simple page per picture instead of the crowded Django admin
forms (user request 2026-12-10).

Two kinds of picture:
- a picture that *is* the row (slideshow photo, gallery photo, flyer): Add makes a new row,
  Remove deletes it;
- a picture that is one field on something bigger (an event's cover, a partner's logo): Add
  first asks which event/partner, Remove only clears the picture, never the event or partner.

Every upload is checked (image, < 5 MB) and re-saved without EXIF/GPS metadata, and every
change is written to the AuditLog.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Any

from django import forms
from django.apps import apps
from django.contrib import messages
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import UploadedFile
from django.db import models
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from PIL import Image, ImageOps

from core.audit import audit
from core.permissions import require
from core.superadmin import super_admin


@dataclass(frozen=True)
class Slot:
    key: str
    heading: str
    where: str
    model: str  # "app_label.Model"
    field: str  # the image field
    alt: str | None  # its alt-text field, if any
    extra: tuple[str, ...] = ()  # other fields edited with the picture
    standalone: bool = True  # True: the row is the picture; False: a field on a bigger thing
    owner: str = ""  # for standalone=False: what to pick on Add ("event", "partner")

    @property
    def model_class(self) -> type[models.Model]:
        return apps.get_model(self.model)

    def with_image(self) -> models.QuerySet:
        return self.model_class.objects.exclude(**{self.field: ""}).exclude(
            **{f"{self.field}__isnull": True}
        )


SLOTS: list[Slot] = [
    Slot("logo", "Site logo", "Header, footer and emails.", "core.SiteSettings", "brand_logo",
         "brand_logo_alt", standalone=False, owner="site"),
    Slot("slides", "Home slideshow", "The big photos at the top of the home page.",
         "core.HeroSlide", "image", "alt_text",
         ("caption", "description", "link_url", "order", "is_active")),
    Slot("banners", "Series banners", "Top photo of Career Week, Football and other series.",
         "events.EventSeries", "hero_image", "hero_image_alt", standalone=False, owner="series"),
    Slot("covers", "Event covers", "The picture on each event card and event page.",
         "events.Event", "cover_image", "cover_image_alt", standalone=False, owner="event"),
    Slot("flyers", "Flyers", "Posters shown on event pages.", "events.Flyer", "image",
         "alt_text", ("event", "label")),
    Slot("news", "News photos", "Pictures on announcements and the news list.",
         "events.Announcement", "image", "image_alt", standalone=False, owner="announcement"),
    Slot("gallery", "Gallery", "Photos of past events and series.", "archive.GalleryImage",
         "image", "alt_text", ("event", "series", "caption", "credit", "order")),
    Slot("partners", "Partner logos", "Logos on the partners page and event pages.",
         "sponsors.Sponsor", "logo", None, standalone=False, owner="partner"),
    Slot("teams", "Team logos", "Football team badges.", "football.Team", "logo", None,
         standalone=False, owner="team"),
    Slot("projects", "Project photos", "Career Fair project pictures.", "programme.Project",
         "image", "image_alt", standalone=False, owner="project"),
    Slot("about_banner", "About page banner", "The photo behind the About page heading.",
         "core.SiteSettings", "about_hero_image", "about_hero_image_alt", standalone=False,
         owner="site"),
    Slot("hub_banner", "Student Hub banner", "The photo behind the Student Hub heading.",
         "core.SiteSettings", "hub_hero_image", "hub_hero_image_alt", standalone=False,
         owner="site"),
    Slot("hub", "Student Hub pictures", "Pictures on Student Hub posts.", "hub.Post", "image",
         "image_alt", standalone=False, owner="post"),
]  # fmt: skip
BY_KEY = {s.key: s for s in SLOTS}


def _slot(key: str) -> Slot:
    try:
        return BY_KEY[key]
    except KeyError:
        raise Http404 from None


def strip_metadata(upload: UploadedFile) -> ContentFile:
    """Re-save the image without EXIF/GPS (photos from phones carry the place they were taken)."""
    upload.seek(0)
    with Image.open(upload) as img:
        fmt = img.format or "JPEG"
        img = ImageOps.exif_transpose(img)
        out = io.BytesIO()
        params: dict[str, Any] = {"quality": 90} if fmt in {"JPEG", "WEBP"} else {}
        if fmt == "GIF":
            img.save(out, format=fmt)
        else:
            if fmt == "JPEG" and img.mode not in {"RGB", "L"}:
                img = img.convert("RGB")
            img.save(out, format=fmt, **params)
    return ContentFile(out.getvalue(), name=upload.name)


class ImageForm(forms.ModelForm):
    """The picture, its description and (for some kinds) a few related fields."""

    def __init__(self, *args: Any, slot: Slot, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.slot = slot
        image = self.fields[slot.field]
        image.widget = forms.FileInput(
            attrs={"accept": "image/jpeg,image/png,image/webp,image/gif"}
        )
        has_current = bool(getattr(self.instance, slot.field, None))
        image.required = not has_current
        image.label = "Replace the picture" if has_current else "Picture"
        image.help_text = "JPEG, PNG, WebP or GIF, under 5 MB. Location data is removed."
        if slot.alt:
            alt = self.fields[slot.alt]
            alt.label = "Describe the picture"
            alt.required = True
            alt.help_text = "For people using screen readers, e.g. 'Students at the Fair'."
            alt.widget = forms.TextInput()

    def clean(self) -> dict[str, Any]:
        data = super().clean()
        upload = data.get(self.slot.field)
        if isinstance(upload, UploadedFile):
            data[self.slot.field] = strip_metadata(upload)
        return data


def _form_class(slot: Slot) -> type[ImageForm]:
    fields = [slot.field, *([slot.alt] if slot.alt else []), *slot.extra]
    return forms.modelform_factory(slot.model_class, form=ImageForm, fields=fields)


def _back() -> HttpResponse:
    return redirect("core:images")


# --- Views -----------------------------------------------------------------------------------


@require(super_admin)
def index(request: HttpRequest) -> HttpResponse:
    sections = []
    for slot in SLOTS:
        qs = slot.with_image()
        items = [
            {
                "url": getattr(obj, slot.field).url,
                "alt": getattr(obj, slot.alt, "") if slot.alt else "",
                "name": str(obj),
                "edit": reverse("core:image_edit", args=[slot.key, obj.pk]),
                "remove": reverse("core:image_remove", args=[slot.key, obj.pk]),
            }
            for obj in qs.order_by("-pk")
        ]
        sections.append({"slot": slot, "items": items, "count": len(items)})
    return render(request, "core/manage/images/index.html", {"sections": sections})


@require(super_admin)
def add(request: HttpRequest, key: str) -> HttpResponse:
    slot = _slot(key)
    if not slot.standalone:
        # Pick the event/partner/... first, then edit its picture.
        choices = slot.model_class.objects.all()
        if slot.model == "core.SiteSettings":
            from core.models import SiteSettings

            return redirect("core:image_edit", slot.key, SiteSettings.load().pk)
        if pk := request.GET.get("pick"):
            obj = get_object_or_404(slot.model_class, pk=pk)
            return redirect("core:image_edit", slot.key, obj.pk)
        return render(
            request,
            "core/manage/images/pick.html",
            {
                "slot": slot,
                "choices": choices,
                "has": set(slot.with_image().values_list("pk", flat=True)),
            },
        )
    form = _form_class(slot)(request.POST or None, request.FILES or None, slot=slot)
    if request.method == "POST" and form.is_valid():
        obj = form.save()
        audit(request.user, "image.added", obj, changes={"kind": slot.key})
        messages.success(request, f"Picture added to {slot.heading}.")
        return _back()
    return render(
        request, "core/manage/images/form.html", {"slot": slot, "form": form, "obj": None}
    )


@require(super_admin)
def edit(request: HttpRequest, key: str, pk: int) -> HttpResponse:
    slot = _slot(key)
    obj = get_object_or_404(slot.model_class, pk=pk)
    form = _form_class(slot)(request.POST or None, request.FILES or None, instance=obj, slot=slot)
    if request.method == "POST" and form.is_valid():
        form.save()
        audit(request.user, "image.changed", obj, changes={"kind": slot.key})
        messages.success(request, "Picture saved.")
        return _back()
    current = getattr(obj, slot.field)
    return render(
        request,
        "core/manage/images/form.html",
        {"slot": slot, "form": form, "obj": obj, "current": current.url if current else None},
    )


@require(super_admin)
def remove(request: HttpRequest, key: str, pk: int) -> HttpResponse:
    slot = _slot(key)
    obj = get_object_or_404(slot.model_class, pk=pk)
    current = getattr(obj, slot.field)
    if request.method == "POST":
        if slot.standalone:
            audit(request.user, "image.removed", obj, changes={"kind": slot.key})
            obj.delete()
        else:
            setattr(obj, slot.field, "")
            if slot.alt:
                setattr(obj, slot.alt, "")
            obj.save()
            audit(request.user, "image.removed", obj, changes={"kind": slot.key})
        messages.success(request, "Picture removed.")
        return _back()
    return render(
        request,
        "core/manage/images/remove.html",
        {"slot": slot, "obj": obj, "current": current.url if current else None},
    )
