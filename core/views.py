from __future__ import annotations

from urllib.parse import urlencode

from django.contrib import messages
from django.db.models import Q
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django_ratelimit.decorators import ratelimit

from .models import HeroSlide, SiteSettings
from .permissions import committee_member, require

MAX_SLIDES = 40
NEWS_ON_HOME = 7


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
        from programme.context import next_ticketed_event, ticket_url

        ticketed = next_ticketed_event(featured, now)
        if ticketed is not None:
            hero_ticket_url = ticket_url(ticketed)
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
        # News: the committee's pinned notices on published events, newest first. Never
        # election notices (EL-04: elections are not featured on Home).
        "pinned_announcements": list(
            Announcement.objects.live(now)
            .filter(pinned=True, event__status=Event.Status.PUBLISHED)
            .exclude(event__type=Event.Type.ELECTIONS)
            .select_related("event")
            .prefetch_related("event__flyers")
            .order_by("-published_at", "-pk")[:NEWS_ON_HOME]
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
    """/about/: the site's story (SiteSettings.about) and the general FAQs."""
    from core.models import Question

    return render(
        request, "core/about.html", {"questions": Question.objects.filter(series__isnull=True)}
    )


@ratelimit(key="ip", rate="5/h", method="POST", block=True)
def contact(request: HttpRequest) -> HttpResponse:
    """/contact/: a message form (kept in the database, emailed to the committee) beside the
    contact details and social accounts from Site settings."""
    from sponsors.services import committee_emails

    from .emails import queue_email
    from .forms import ContactForm

    form = ContactForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        message = form.save()
        queue_email(
            committee_emails(),
            f"Website message: {message.subject}",
            "core/emails/contact_committee",
            {"contact": message},
        )
        messages.success(request, "Thank you! Your message has been sent. We'll reply by email.")
        return redirect("core:contact")
    return render(request, "core/contact.html", {"form": form})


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


def csrf_failure(request: HttpRequest, reason: str = "") -> HttpResponse:
    """A form's security token went stale: the page sat open while someone signed in or out on
    the same browser, or it was open for a long time. Sign-in reloads itself; other forms say
    plainly what to do instead of Django's bare "Forbidden"."""
    from django.contrib import messages
    from django.shortcuts import redirect
    from django.utils.http import url_has_allowed_host_and_scheme

    if request.path == reverse("accounts:login"):
        messages.info(
            request, "The sign-in page had expired, so we reloaded it. Please sign in again."
        )
        next_url = request.GET.get("next", "")
        url = reverse("accounts:login")
        if next_url and url_has_allowed_host_and_scheme(next_url, {request.get_host()}):
            url += "?" + urlencode({"next": next_url}, safe="/")
        return redirect(url)
    return render(
        request,
        "core/error.html",
        {
            "title": "This page had expired",
            "body": "Someone may have signed in or out on this browser since the page opened. "
            "Go back, reload the page and try again. Nothing was saved.",
        },
        status=403,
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


def media(request: HttpRequest, path: str) -> HttpResponse:
    """An uploaded file (photo, flyer, PDF) from MEDIA_ROOT, when there is no S3 bucket.
    django.views.static.serve refuses paths outside MEDIA_ROOT. Upload names never change once
    saved (Django picks a new name rather than overwrite), so browsers may keep them a week."""
    from django.conf import settings
    from django.views.static import serve

    response = serve(request, path, document_root=settings.MEDIA_ROOT)
    response["Cache-Control"] = "public, max-age=604800"
    return response


def health(request: HttpRequest) -> HttpResponse:
    """For the host's health check: 200 once the app and its database answer."""
    from django.db import connection

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:  # noqa: BLE001 - any database failure means "not ready"
        return HttpResponse("database unavailable", status=503, content_type="text/plain")
    return HttpResponse("ok", content_type="text/plain")
