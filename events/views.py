"""Public event pages: calendar (FR-02), event page (FR-03), sharing (FR-04), .ics (FR-05)."""

from __future__ import annotations

from datetime import date

from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from core.sharing import og_context, share_links

from . import calendar as cal
from .forms import EventFilterForm
from .models import Event, EventSeries
from .permissions import can_preview_event, can_view_event


def _listing_queryset(filters: dict[str, str]):
    qs = Event.objects.published().select_related("series")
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
        context["events"] = list(qs.not_ended(now).order_by("starts_at"))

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


def event_detail(request: HttpRequest, slug: str) -> HttpResponse:
    event = _get_visible_event(request, slug)
    now = timezone.now()
    cover_url = event.cover_image.url if event.cover_image else ""
    from elections.context import election_context
    from sponsors.visibility import event_sponsors
    from tickets.services import types_on_sale

    presented, logos = event_sponsors(event)
    context = {
        "event": event,
        "presented_by": presented,
        "sponsor_logos": logos,
        "is_preview": not event.is_public,
        "can_manage": can_preview_event(request.user, event) and not event.is_public,
        "programme": list(event.programme_items.all()),
        "ticket_types": types_on_sale(event, now),
        "election": election_context(event),
        "announcements": list(event.announcements.live(now)),
        "organisers": event.organisers,
        "is_past": event.has_ended(now),
        "is_live": event.has_started(now) and not event.has_ended(now),
        "countdown": cal.countdown_text(event.starts_at, now),
        "google_calendar_url": cal.google_calendar_url(event),
        "share": share_links(event.get_absolute_url(), event.title),
        **og_context(event.title, event.summary, cover_url, og_type="article"),
    }
    return render(request, "events/event_detail.html", context)


def event_ics(request: HttpRequest, slug: str) -> HttpResponse:
    event = _get_visible_event(request, slug)
    response = HttpResponse(cal.event_ics(event), content_type="text/calendar; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{event.slug}.ics"'
    return response
