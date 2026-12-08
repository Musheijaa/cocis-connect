from __future__ import annotations

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils import timezone

from accounts.roles import Role, has_role, is_super_admin

from .models import SiteSettings
from .permissions import committee_member, require


def home(request: HttpRequest) -> HttpResponse:
    """FR-01: Up next, featured series, next 6 events, pinned announcements, sponsors by tier."""
    from events.calendar import countdown_text
    from events.models import Announcement, Event
    from events.upnext import get_up_next

    now = timezone.now()
    site_settings = SiteSettings.load()
    up_next = get_up_next(now)
    upcoming = Event.objects.published().not_ended(now).select_related("series")
    from sponsors.visibility import logos_for, presented_by

    featured = site_settings.featured_series
    context = {
        "presented_by": presented_by(featured),
        "sponsor_logos": logos_for(featured),
        "up_next": up_next,
        "up_next_countdown": countdown_text(up_next.starts_at, now) if up_next else "",
        "featured_series": site_settings.featured_series,
        "next_events": list(upcoming.order_by("starts_at")[:6]),
        "pinned_announcements": list(
            Announcement.objects.live(now)
            .filter(pinned=True, event__in=upcoming)
            .select_related("event")[:3]
        ),
    }
    return render(request, "core/home.html", context)


def privacy(request: HttpRequest) -> HttpResponse:
    return render(request, "core/privacy.html")


@require(committee_member)
def manage_dashboard(request: HttpRequest) -> HttpResponse:
    user = request.user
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
        "is_election_officer": has_role(user, Role.ELECTION_OFFICER),
        "is_super_admin": is_super_admin(user),
        "contribution_events": (
            Event.objects.filter(contribution_target_ugx__isnull=False).order_by("starts_at")
            if has_role(user, Role.TREASURER)
            else []
        ),
    }
    return render(request, "core/manage/dashboard.html", context)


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
