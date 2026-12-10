"""Public event pages: calendar (FR-02), event page (FR-03), sharing (FR-04), .ics (FR-05)."""

from __future__ import annotations

from datetime import date

from django.contrib import messages
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from django_ratelimit.decorators import ratelimit

from core.pageviews import record_view
from core.sharing import og_context, share_links

from . import calendar as cal
from .forms import EventFilterForm
from .models import Event, EventSeries
from .permissions import can_preview_event, can_view_event
from .rsvp import RSVPForm, create_rsvp, rsvp_open


def _listing_queryset(filters: dict[str, str]):
    # Elections live on CoCIS Decides (/decides/), not in the events calendar (user, 10 Dec).
    qs = Event.objects.published().exclude(type=Event.Type.ELECTIONS).select_related("series")
    if filters["type"]:
        qs = qs.filter(type=filters["type"])
    if filters["audience"]:
        qs = qs.filter(audience=filters["audience"])
    if filters["series"]:
        qs = qs.filter(series__slug=filters["series"])
    return qs


def event_calendar(request: HttpRequest) -> HttpResponse:
    form = EventFilterForm(request.GET or None)
    filters = form.cleaned_or_default()
    qs = _listing_queryset(filters)
    now = timezone.now()
    context: dict = {"form": form, "filters": filters, "now": now}

    if filters["series"]:
        context["series"] = EventSeries.objects.filter(slug=filters["series"]).first()

    if filters["view"] == "month":
        today = timezone.localdate()
        year, month = today.year, today.month
        if filters["month"]:
            year, month = (int(x) for x in filters["month"].split("-"))
        start, end = cal.month_bounds(year, month)
        events = list(qs.filter(starts_at__lt=end, ends_at__gt=start))
        prev_y, prev_m = cal.shift_month(year, month, -1)
        next_y, next_m = cal.shift_month(year, month, 1)
        context.update(
            weeks=cal.month_grid(year, month, events, today=today),
            month_label=date(year, month, 1).strftime("%B %Y"),
            prev_month=f"{prev_y}-{prev_m:02d}",
            next_month=f"{next_y}-{next_m:02d}",
            month_events=events,
            weekday_names=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
        )
    elif filters["when"] == "past":
        context["events"] = list(qs.ended(now).order_by("-starts_at")[:100])
    else:
        # One simple list (user, 10 Dec): what's coming, then past events underneath.
        context["events"] = list(qs.not_ended(now).order_by("starts_at"))
        context["past_events"] = list(qs.ended(now).order_by("-starts_at")[:30])

    context["query_base"] = _query_without(request, ("view", "month", "when"))
    return render(request, "events/calendar.html", context)


def _query_without(request: HttpRequest, keys: tuple[str, ...]) -> str:
    params = request.GET.copy()
    for key in keys:
        params.pop(key, None)
    encoded = params.urlencode()
    return f"{encoded}&" if encoded else ""


def _get_visible_event(request: HttpRequest, slug: str) -> Event:
    event = get_object_or_404(Event.objects.select_related("series", "owner"), slug=slug)
    # Unpublished events are 404, not 403, so drafts don't leak.
    if not can_view_event(request.user, event):
        raise Http404
    return event


def _rsvp_initial(request: HttpRequest) -> dict[str, str]:
    user = request.user
    if not user.is_authenticated:
        return {}
    return {"name": user.full_name, "email": user.email, "reg_number": user.reg_number}


def event_detail(
    request: HttpRequest, slug: str, rsvp_form: RSVPForm | None = None, status: int = 200
) -> HttpResponse:
    event = _get_visible_event(request, slug)
    now = timezone.now()
    if event.is_public:
        record_view(request, event)
    from archive.context import past_event_extras

    cover_url = event.cover_image.url if event.cover_image else ""
    from elections.context import election_context
    from sponsors.visibility import event_sponsors

    logos = event_sponsors(event)
    context = {
        # The event page shows the main flyer only; the Dinner page also shows the instalments
        # flyer beside its tickets (user, 10 Dec).
        "flyers": list(event.flyers.all())[:1],
        "event": event,
        "sponsor_logos": logos,
        "is_preview": not event.is_public,
        "can_manage": can_preview_event(request.user, event) and not event.is_public,
        # The preview banner links each person where they can act: organisers to their
        # events, approvers to the queue (no links to pages they can't open).
        "preview_manage_url": _preview_manage_url(request.user, event),
        "programme": list(event.programme_items.all()),
        "election": election_context(event),
        "announcements": list(event.announcements.live(now)),
        "rsvp_form": (
            rsvp_form or RSVPForm(event=event, initial=_rsvp_initial(request))
            if rsvp_open(event, now)
            else None
        ),
        **(past_event_extras(event) if event.has_ended(now) else {}),
        "organisers": event.organisers,
        "is_past": event.has_ended(now),
        "is_live": event.has_started(now) and not event.has_ended(now),
        "countdown": cal.countdown_text(event.starts_at, now),
        "google_calendar_url": cal.google_calendar_url(event),
        "share": share_links(event.get_absolute_url(), event.title),
        **og_context(event.title, event.summary, cover_url, og_type="article"),
    }
    return render(request, "events/event_detail.html", context, status=status)


@require_POST
@ratelimit(key="ip", rate="20/h", method="POST", block=True)
def event_rsvp(request: HttpRequest, slug: str) -> HttpResponse:
    """FR-06. No account needed (FR-06 asks only for name, email and an optional reg no.)."""
    event = _get_visible_event(request, slug)
    if not rsvp_open(event):
        messages.error(request, "RSVPs are closed for this event.")
        return redirect(event)
    form = RSVPForm(request.POST, event=event)
    if form.is_valid():
        if create_rsvp(form, request.user) is None:
            form.add_error("email", "This email address already has a place at this event.")
        else:
            messages.success(
                request,
                "You're on the list. We've emailed you a confirmation and will remind you before it starts.",
            )
            return redirect(f"{event.get_absolute_url()}#rsvp")
    return event_detail(request, slug, rsvp_form=form, status=400)


def event_ics(request: HttpRequest, slug: str) -> HttpResponse:
    event = _get_visible_event(request, slug)
    response = HttpResponse(cal.event_ics(event), content_type="text/calendar; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{event.slug}.ics"'
    return response


def _preview_manage_url(user, event: Event) -> str:
    from django.urls import reverse

    from .permissions import can_approve_events, is_event_organiser

    if event.is_public:
        return ""
    if is_event_organiser(user, event):
        return reverse("events_manage:list")
    if can_approve_events(user) and event.status == Event.Status.PENDING:
        return reverse("events_manage:approvals")
    return ""
