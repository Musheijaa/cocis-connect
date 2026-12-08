"""Door check-in (spec §8): camera scan with manual code entry as the fallback."""

from __future__ import annotations

from datetime import timedelta

from django.contrib import messages
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.audit import audit
from core.permissions import require
from events.permissions import event_check
from payments.permissions import is_treasurer

from . import services
from .forms import TicketTypeForm
from .models import Order, Ticket, TicketType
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


# --- Ticket types: Treasurer only (PLAN.md decision 2026-12-08) -------------------------------


def _changes(form) -> dict[str, list[str]]:
    return {
        name: [str(form.initial.get(name, "")), str(form.cleaned_data.get(name, ""))]
        for name in form.changed_data
    }


@require(is_treasurer)
def ticket_types(request: HttpRequest) -> HttpResponse:
    from events.models import Event

    events = (
        Event.objects.exclude(status=Event.Status.CANCELLED)
        .filter(ends_at__gte=timezone.now() - timedelta(days=60))
        .prefetch_related("ticket_types")
        .order_by("starts_at")
    )
    return render(request, "tickets/manage/ticket_types.html", {"events": events})


def _save_ticket_type(request: HttpRequest, event, instance: TicketType | None) -> HttpResponse:
    form = TicketTypeForm(request.POST or None, instance=instance, event=event)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            tt = form.save(commit=False)
            tt.event = event
            tt.save()
            action = "ticket_type.updated" if instance else "ticket_type.created"
            audit(request.user, action, tt, changes=_changes(form))
        messages.success(request, f"Saved “{tt.name}” for {event.title}.")
        return redirect("tickets_manage:ticket_types")
    return render(
        request,
        "tickets/manage/ticket_type_form.html",
        {"form": form, "event": event, "ticket_type": instance},
    )


@require(is_treasurer)
def ticket_type_new(request: HttpRequest, slug: str) -> HttpResponse:
    from events.models import Event

    return _save_ticket_type(request, get_object_or_404(Event, slug=slug), None)


@require(is_treasurer)
def ticket_type_edit(request: HttpRequest, pk: int) -> HttpResponse:
    tt = get_object_or_404(TicketType.objects.select_related("event"), pk=pk)
    return _save_ticket_type(request, tt.event, tt)


@require_POST
@require(is_treasurer)
def ticket_type_delete(request: HttpRequest, pk: int) -> HttpResponse:
    tt = get_object_or_404(TicketType, pk=pk)
    if tt.lines.exists():
        messages.error(
            request, "This ticket type has orders, so it can't be deleted. End its sales instead."
        )
    else:
        audit(
            request.user,
            "ticket_type.deleted",
            tt,
            changes={"name": tt.name, "price_ugx": tt.price_ugx},
        )
        tt.delete()
        messages.success(request, "Ticket type deleted.")
    return redirect("tickets_manage:ticket_types")
