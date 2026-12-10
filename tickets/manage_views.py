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
            "door_payments": is_treasurer(request.user),
        },
    )


# --- Door payments (Treasurer, docs/TREASURER_PLAN.md) --------------------------------------


def _door_orders(event, q: str):
    from django.db.models import Q

    q = q.strip()
    if len(q) < 2:
        return []
    return list(
        Order.objects.filter(event=event)
        .exclude(status__in=[Order.Status.CANCELLED, Order.Status.REFUNDED, Order.Status.FAILED])
        .filter(
            Q(buyer_name__icontains=q)
            | Q(phone__icontains=q.replace(" ", ""))
            | Q(reference__iexact=q)
            | Q(lines__holder_name__icontains=q)
            | Q(lines__guest_name__icontains=q)
        )
        .distinct()
        .prefetch_related("tickets", "lines__ticket_type")[:10]
    )


def _door_template(request) -> str:
    """HTMX gets the partial; without JavaScript, a full page."""
    if request.headers.get("HX-Request"):
        return "tickets/manage/door_results.html"
    return "tickets/manage/door_page.html"


def _door_context(request, event, orders, form=None, error="", done=""):
    from payments.finance_forms import DoorPaymentForm
    from payments.services import order_balance

    return {
        "event": event,
        "orders": [
            {
                "order": o,
                "balance": order_balance(o) if o.status != Order.Status.PAID else 0,
                "form": (
                    form
                    if form is not None
                    else DoorPaymentForm(initial={"amount_ugx": order_balance(o) or None})
                ),
                "tickets": [t for t in o.tickets.all() if not t.is_void],
            }
            for o in orders
        ],
        "error": error,
        "done": done,
        "q": request.GET.get("q", ""),
    }


@require(lambda user, slug, **_: is_treasurer(user) and event_check(can_check_in)(user, slug=slug))
def door_lookup(request: HttpRequest, slug: str) -> HttpResponse:
    from events.models import Event

    event = get_object_or_404(Event, slug=slug)
    orders = _door_orders(event, request.GET.get("q", ""))
    return render(request, _door_template(request), _door_context(request, event, orders))


@require(lambda user, slug, **_: is_treasurer(user) and event_check(can_check_in)(user, slug=slug))
@require_POST
def door_pay(request: HttpRequest, slug: str, reference: str) -> HttpResponse:
    from events.models import Event
    from payments.finance_forms import DoorPaymentForm
    from payments.models import OfflinePayment
    from payments.services import PaymentRuleError, record_offline_payment

    event = get_object_or_404(Event, slug=slug)
    order = get_object_or_404(Order, event=event, reference=reference)
    form = DoorPaymentForm(request.POST)
    error = done = ""
    if form.is_valid():
        try:
            payment = record_offline_payment(
                actor=request.user,
                order=order,
                amount_ugx=form.cleaned_data["amount_ugx"],
                method=form.cleaned_data["method"],
                reference=form.cleaned_data["reference"],
                note="Paid at the door",
            )
        except (PaymentRuleError, services.PurchaseError) as exc:
            error = str(exc)
        else:
            form = None
            if payment.status == OfflinePayment.Status.PENDING_APPROVAL:
                done = (
                    f"UGX {payment.amount_ugx:,} recorded, but it is above the second-approval "
                    "limit: it counts (and the ticket is issued) once someone else approves it."
                )
            else:
                done = f"UGX {payment.amount_ugx:,} received."
    order.refresh_from_db()
    ctx = _door_context(request, event, [order], form=form, error=error, done=done)
    return render(request, _door_template(request), ctx)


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
