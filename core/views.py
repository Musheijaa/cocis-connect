from __future__ import annotations

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

from accounts.roles import Role, has_role, is_super_admin

from .permissions import committee_member, require


def home(request: HttpRequest) -> HttpResponse:
    # Up next, featured series, events, announcements and sponsors arrive in milestones 2–4.
    return render(request, "core/home.html")


def privacy(request: HttpRequest) -> HttpResponse:
    return render(request, "core/privacy.html")


@require(committee_member)
def manage_dashboard(request: HttpRequest) -> HttpResponse:
    user = request.user
    context = {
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
