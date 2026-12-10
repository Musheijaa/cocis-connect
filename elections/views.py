from __future__ import annotations

from django.contrib import messages
from django.db import transaction
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from core.audit import audit
from core.permissions import require
from events.models import Event
from events.permissions import can_edit_event, event_check

from .context import election_events
from .forms import ElectionInfoForm, PositionFormSet
from .models import ElectionInfo


def decides(request: HttpRequest) -> HttpResponse:
    """/decides/: upcoming and past CoCIS elections."""
    now = timezone.now()
    events = list(election_events())
    from events.models import EventSeries

    series = EventSeries.objects.filter(kind=EventSeries.Kind.ELECTIONS).order_by("-year").first()
    return render(
        request,
        "elections/decides.html",
        {
            "series": series,
            "questions": series.questions.all() if series else [],
            "upcoming": sorted(
                (e for e in events if not e.has_ended(now)), key=lambda e: e.starts_at
            ),
            "past": [e for e in events if e.has_ended(now)],
        },
    )


@require(event_check(can_edit_event))
def edit_details(request: HttpRequest, slug: str) -> HttpResponse:
    """The event's organisers add voting details, positions and candidate names."""
    event = get_object_or_404(Event, slug=slug)
    if event.type != Event.Type.ELECTIONS:
        raise Http404
    info = ElectionInfo.objects.filter(event=event).first() or ElectionInfo(event=event)
    form = ElectionInfoForm(request.POST or None, instance=info)
    positions = PositionFormSet(request.POST or None, instance=event)
    if request.method == "POST" and form.is_valid() and positions.is_valid():
        with transaction.atomic():
            form.save()
            positions.save()
            if event.status == Event.Status.PUBLISHED:
                audit(
                    request.user,
                    "election.details_updated",
                    event,
                    changes={
                        "positions": {
                            p.title: p.candidates for p in event.election_positions.all()
                        },
                        "results_url": info.results_url,
                    },
                )
        messages.success(request, "Election details saved.")
        return redirect("events_manage:list")
    return render(
        request,
        "elections/manage/details.html",
        {"event": event, "form": form, "positions": positions},
    )
