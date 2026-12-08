"""Door check-in (spec §8): camera scan with manual code entry as the fallback."""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render

from core.permissions import require
from events.permissions import event_check

from . import services
from .models import Order, Ticket
from .permissions import can_check_in


@require(event_check(can_check_in))
def checkin(request: HttpRequest, slug: str) -> HttpResponse:
    from events.models import Event

    event = get_object_or_404(Event, slug=slug)
    result = None
    if request.method == "POST":
        result = services.check_in(event, request.POST.get("code", ""), request.user)
        if request.headers.get("HX-Request"):
            return render(request, "tickets/manage/checkin_result.html", {"result": result})
    valid = Ticket.objects.filter(
        ticket_type__event=event, is_void=False, order__status=Order.Status.PAID
    )
    return render(
        request,
        "tickets/manage/checkin.html",
        {
            "event": event,
            "result": result,
            "issued": valid.count(),
            "checked_in": valid.filter(checked_in_at__isnull=False).count(),
        },
    )
