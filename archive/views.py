"""FR-14 archive and galleries; FR-15 impact reports."""

from __future__ import annotations

from itertools import groupby

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Prefetch
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from django_ratelimit.decorators import ratelimit

from core.audit import audit
from core.permissions import require
from events.models import Event, EventSeries
from events.permissions import event_check, is_event_organiser
from football.models import Tournament
from football.permissions import can_manage_tournament, tournament_check

from . import impact
from .forms import GalleryImageForm
from .models import GalleryImage
from .permissions import can_view_impact


def archive(request: HttpRequest) -> HttpResponse:
    """Past events, newest first, with a photo, winners and thank-yous; finished series on top."""
    now = timezone.now()
    events = (
        Event.objects.published()
        .ended(now)
        .select_related("series")
        .annotate(photo_count=Count("gallery_images", distinct=True))
        .prefetch_related(
            Prefetch("gallery_images", queryset=GalleryImage.objects.order_by("order", "pk"))
        )
        .order_by("-starts_at")
    )
    page = Paginator(events, 24).get_page(request.GET.get("page"))
    years = [(year, list(items)) for year, items in groupby(page, key=lambda e: e.starts_at.year)]
    series = [
        s
        for s in EventSeries.objects.exclude(kind=EventSeries.Kind.ELECTIONS).order_by(
            "-year", "name"
        )
        if s.is_over(now)
    ]
    return render(
        request, "archive/archive.html", {"page": page, "years": years, "series_list": series}
    )


@ratelimit(key="user_or_ip", rate="120/h", method="POST", block=True)
def _gallery_upload_guard(request: HttpRequest) -> None:
    """Rate limit for photo uploads; raises Ratelimited (429) when exceeded."""


def _gallery_manage(request: HttpRequest, *, title: str, back: str, owner: dict) -> HttpResponse:
    _gallery_upload_guard(request)
    photos = GalleryImage.objects.filter(**owner)
    form = GalleryImageForm(
        request.POST or None, request.FILES or None, instance=GalleryImage(**owner)
    )
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Photo added.")
        return redirect(request.path)
    return render(
        request,
        "archive/manage/gallery.html",
        {"form": form, "photos": photos, "title": title, "back": back},
    )


@require(event_check(is_event_organiser))
def event_gallery(request: HttpRequest, slug: str) -> HttpResponse:
    event = get_object_or_404(Event, slug=slug)
    return _gallery_manage(
        request,
        title=f"Gallery: {event.title}",
        back=event.get_absolute_url(),
        owner={"event": event},
    )


@require(tournament_check(can_manage_tournament))
def tournament_gallery(request: HttpRequest, year: int) -> HttpResponse:
    t = get_object_or_404(Tournament, year=year)
    return _gallery_manage(
        request, title=f"Gallery: {t.name}", back=t.get_absolute_url(), owner={"series": t.series}
    )


def _can_delete_photo(user, pk: int, **_) -> bool:
    photo = get_object_or_404(GalleryImage.objects.select_related("event", "series"), pk=pk)
    if photo.event_id:
        return is_event_organiser(user, photo.event)
    tournament = Tournament.objects.filter(series=photo.series_id).first()
    return tournament is not None and can_manage_tournament(user, tournament)


@require_POST
@require(_can_delete_photo)
def photo_delete(request: HttpRequest, pk: int) -> HttpResponse:
    photo = get_object_or_404(GalleryImage, pk=pk)
    audit(request.user, "gallery.photo_deleted", photo, changes={"image": photo.image.name})
    photo.delete()
    messages.success(request, "Photo removed.")
    return redirect(request.POST.get("next") or "core:manage")


@require(lambda user, **_: can_view_impact(user))
def impact_event(request: HttpRequest, slug: str) -> HttpResponse:
    event = get_object_or_404(Event, slug=slug)
    return render(request, "archive/impact.html", {"report": impact.event_report(event)})


@require(lambda user, **_: can_view_impact(user))
def impact_series(request: HttpRequest, slug: str) -> HttpResponse:
    series = get_object_or_404(EventSeries, slug=slug)
    return render(request, "archive/impact.html", {"report": impact.series_report(series)})


@require(lambda user, **_: can_view_impact(user))
def impact_index(request: HttpRequest) -> HttpResponse:
    return render(
        request,
        "archive/impact_index.html",
        {
            "series_list": EventSeries.objects.order_by("-year", "name"),
            "events": Event.objects.published().order_by("-starts_at")[:100],
        },
    )
