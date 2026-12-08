from __future__ import annotations

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils import timezone

from accounts.roles import Role, has_role, is_super_admin

from .models import SiteSettings
from .permissions import committee_member, require


def home(request: HttpRequest) -> HttpResponse:
    """FR-01. The Up next banner arrives in milestone 3 and sponsor logos in milestone 4."""
    from events.models import Announcement, Event

    now = timezone.now()
    site_settings = SiteSettings.load()
    upcoming = Event.objects.published().not_ended(now).select_related("series")
    context = {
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
    from events.models import Event

    context = {
        "pending_count": Event.objects.filter(status=Event.Status.PENDING).count(),
        "is_organiser": has_role(user, Role.ORGANISER),
        "is_treasurer": has_role(user, Role.TREASURER),
        "is_approver": has_role(user, Role.APPROVER),
        "is_election_officer": has_role(user, Role.ELECTION_OFFICER),
        "is_super_admin": is_super_admin(user),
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
