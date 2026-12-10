from __future__ import annotations

from django.db.models import Q
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django_ratelimit.decorators import ratelimit

from .models import HeroSlide, SiteSettings
from .permissions import committee_member, require

MAX_SLIDES = 40


def home(request: HttpRequest) -> HttpResponse:
    """FR-01: Up next, featured series, next 6 events, pinned announcements, partners."""
    from events.calendar import countdown_parts, countdown_text
    from events.models import Announcement, Event
    from events.upnext import get_up_next

    from .home_bento import bento

    now = timezone.now()
    site_settings = SiteSettings.load()
    up_next = get_up_next(now, neutral=True)
    # EL-04: election events are never featured on Home (they stay in the calendar).
    upcoming = (
        Event.objects.published()
        .not_ended(now)
        .select_related("series")
        .exclude(type=Event.Type.ELECTIONS)
        .exclude(series__kind="elections")
    )
    from sponsors.visibility import partner_list

    featured = site_settings.featured_series
    if featured is not None and featured.kind == featured.Kind.ELECTIONS:
        featured = None  # EL-04, even if set directly in the database
    hero_ticket_url = ""
    if featured is not None:
        from programme.context import next_ticketed_event

        ticketed = next_ticketed_event(featured, now)
        if ticketed is not None:
            hero_ticket_url = reverse("tickets:buy", args=[ticketed.slug])
    context = {
        # Only the first photo loads with the page; the rest load one by one as they show.
        "hero_slides": list(HeroSlide.objects.filter(is_active=True)[:MAX_SLIDES]),
        "hero_ticket_url": hero_ticket_url,
        "bento": bento(featured, now),
        "partners": partner_list(featured),
        "up_next": up_next,
        "up_next_countdown": countdown_text(up_next.starts_at, now) if up_next else "",
        "up_next_parts": countdown_parts(up_next.starts_at, now) if up_next else None,
        "featured_series": featured,
        "next_events": list(upcoming.order_by("starts_at")[:6]),
        "pinned_announcements": list(
            Announcement.objects.live(now)
            .filter(pinned=True, event__in=upcoming)
            .select_related("event")
            .prefetch_related("event__flyers")
            .order_by("-published_at")[:6]
        ),
    }
    return render(request, "core/home.html", context)


def photo_credits(request: HttpRequest) -> HttpResponse:
    """Attribution for photos used under a licence (e.g. CC BY-SA from Wikimedia Commons)."""
    from events.models import Event, EventSeries

    photos = [
        (s.caption or s.alt_text, s.credit, s.credit_url, "Home page slideshow")
        for s in HeroSlide.objects.filter(is_active=True).exclude(credit="")
    ]
    photos += [
        (s.name, s.hero_image_credit, s.hero_image_credit_url, "Series page")
        for s in EventSeries.objects.exclude(hero_image="").exclude(hero_image_credit="")
    ]
    from archive.models import GalleryImage

    photos += [
        (
            p.caption or p.alt_text,
            p.credit,
            p.credit_url,
            f"Gallery: {p.event.title if p.event_id else p.series.name}",
        )
        for p in GalleryImage.objects.exclude(credit="")
        .filter(Q(event__status=Event.Status.PUBLISHED) | Q(series__isnull=False))
        .select_related("event", "series")
    ]
    photos += [
        (e.title, e.cover_image_credit, e.cover_image_credit_url, "Event page")
        for e in Event.objects.published().exclude(cover_image="").exclude(cover_image_credit="")
    ]
    return render(request, "core/photo_credits.html", {"photos": photos})


def about(request: HttpRequest) -> HttpResponse:
    """/about/: the site's story (SiteSettings.about), live figures, who the site is for and the
    general FAQs."""
    from archive.models import GalleryImage
    from core.models import Question
    from events.models import Event
    from football.models import Team

    now = timezone.now()
    published = Event.objects.published()
    figures = [
        (n, label)
        for n, label in (
            (published.filter(ends_at__gte=now).count(), "upcoming events"),
            (published.filter(ends_at__lt=now).count(), "past events in the archive"),
            (GalleryImage.objects.count(), "photos in the galleries"),
            (Team.objects.count(), "football teams"),
        )
        if n
    ]
    return render(
        request,
        "core/about.html",
        {"questions": Question.objects.filter(series__isnull=True), "figures": figures},
    )


def privacy(request: HttpRequest) -> HttpResponse:
    return render(request, "core/privacy.html")


@require(committee_member)
def manage_dashboard(request: HttpRequest) -> HttpResponse:
    """Admin overview: live numbers for the user's roles (core.manage_stats)."""
    from .manage_stats import overview

    return render(request, "core/manage/dashboard.html", overview(request.user))


def _managed_tournaments(user) -> list:
    from football.models import Tournament
    from football.permissions import can_manage_tournament

    return [
        t for t in Tournament.objects.select_related("series") if can_manage_tournament(user, t)
    ]


@ratelimit(key="ip", rate="60/m", method="GET", block=True)
def search_page(request: HttpRequest) -> HttpResponse:
    from .search import search

    results = search(request.GET.get("q", ""))
    return render(request, "core/search.html", {"results": results})


def ratelimited(request: HttpRequest, exception: Exception | None = None) -> HttpResponse:
    return render(
        request,
        "core/error.html",
        {
            "title": "Too many attempts",
            "body": "Please wait a few minutes and try again.",
        },
        status=429,
    )


def forbidden(request: HttpRequest, exception: Exception | None = None) -> HttpResponse:
    return render(
        request,
        "core/error.html",
        {
            "title": "Not allowed",
            "body": "Your account doesn't have access to this page.",
        },
        status=403,
    )


def not_found(request: HttpRequest, exception: Exception | None = None) -> HttpResponse:
    return render(
        request,
        "core/error.html",
        {
            "title": "Page not found",
            "body": "The page may have moved, or the event may not be published yet.",
        },
        status=404,
    )


def health(request: HttpRequest) -> HttpResponse:
    return HttpResponse("ok", content_type="text/plain")
