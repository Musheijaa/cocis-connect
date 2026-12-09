from __future__ import annotations

from dataclasses import dataclass

from django.db.models import Q
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django_ratelimit.decorators import ratelimit

from accounts.roles import Role, has_role, is_super_admin

from .models import HeroSlide, SiteSettings
from .permissions import committee_member, require


@dataclass(frozen=True)
class QuickLink:
    label: str
    url: str
    icon: str


def home(request: HttpRequest) -> HttpResponse:
    """FR-01: Up next, featured series, next 6 events, pinned announcements, sponsors by tier."""
    from events.calendar import countdown_parts, countdown_text
    from events.models import Announcement, Event
    from events.upnext import get_up_next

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
    from sponsors.visibility import logos_for, presented_by

    featured = site_settings.featured_series
    if featured is not None and featured.kind == featured.Kind.ELECTIONS:
        featured = None  # EL-04, even if set directly in the database
    hero_ticket_url, quick_links = "", []
    quick_links.append(QuickLink("Events calendar", reverse("events:calendar"), "calendar"))
    if featured is not None:
        from programme.context import next_ticketed_event

        quick_links.append(
            QuickLink(featured.name.replace("CoCIS ", ""), featured.get_absolute_url(), "briefcase")
        )
        ticketed = next_ticketed_event(featured, now)
        if ticketed is not None:
            hero_ticket_url = reverse("tickets:buy", args=[ticketed.slug])
            quick_links.append(QuickLink("Buy tickets", hero_ticket_url, "ticket"))
    quick_links.append(QuickLink("Partners", reverse("sponsors:partners"), "handshake"))
    if featured is not None and featured.kind != featured.Kind.ELECTIONS:
        quick_links.append(
            QuickLink("Donate", reverse("programme:donate", args=[featured.slug]), "heart")
        )
    context = {
        "hero_slides": list(HeroSlide.objects.filter(is_active=True)[:8]),
        "hero_ticket_url": hero_ticket_url,
        "quick_links": quick_links,
        "presented_by": presented_by(featured),
        "sponsor_logos": logos_for(featured),
        "up_next": up_next,
        "up_next_countdown": countdown_text(up_next.starts_at, now) if up_next else "",
        "up_next_parts": countdown_parts(up_next.starts_at, now) if up_next else None,
        "featured_series": featured,
        "next_events": list(upcoming.order_by("starts_at")[:6]),
        "pinned_announcements": list(
            Announcement.objects.live(now)
            .filter(pinned=True, event__in=upcoming)
            .select_related("event")[:3]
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


def privacy(request: HttpRequest) -> HttpResponse:
    return render(request, "core/privacy.html")


@require(committee_member)
def manage_dashboard(request: HttpRequest) -> HttpResponse:
    user = request.user
    from archive.permissions import can_view_impact
    from events.models import Event, EventSeries
    from programme.permissions import can_manage_dinner, can_manage_fair

    career_weeks = [
        (s, can_manage_fair(user, s), can_manage_dinner(user, s))
        for s in EventSeries.objects.filter(kind=EventSeries.Kind.CAREER_WEEK).select_related(
            "fair_event", "dinner_event"
        )
    ]
    context = {
        "career_weeks": [cw for cw in career_weeks if cw[1] or cw[2]],
        "pending_count": Event.objects.filter(status=Event.Status.PENDING).count(),
        "is_organiser": has_role(user, Role.ORGANISER),
        "is_treasurer": has_role(user, Role.TREASURER),
        "is_approver": has_role(user, Role.APPROVER),
        "is_super_admin": is_super_admin(user),
        "can_view_impact": can_view_impact(user),
        "tournaments": _managed_tournaments(user),
        "treasurer_events": (
            Event.objects.published().order_by("-starts_at")[:12]
            if has_role(user, Role.TREASURER)
            else []
        ),
        "contribution_events": (
            Event.objects.filter(contribution_target_ugx__isnull=False).order_by("starts_at")
            if has_role(user, Role.TREASURER)
            else []
        ),
    }
    return render(request, "core/manage/dashboard.html", context)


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
