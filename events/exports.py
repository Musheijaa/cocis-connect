"""Per-event CSVs (FR-09): attendees, tickets and payments. Organisers of the event, the
Treasurer and the Super-admin only (can_view_attendees)."""

from __future__ import annotations

from django.http import HttpResponse

from core.csvexport import csv_response

from .models import Event


def attendees_csv(event: Event) -> HttpResponse:
    from tickets.models import Order, Ticket

    rows = [
        ("RSVP", r.name, r.email, r.reg_number, "", "", r.attended, r.created_at)
        for r in event.rsvps.all()
    ]
    tickets = Ticket.objects.filter(
        ticket_type__event=event, is_void=False, order__status=Order.Status.PAID
    ).select_related("order", "ticket_type")
    rows += [
        (
            "Ticket",
            t.people,
            t.order.email,
            t.reg_number,
            t.ticket_type.name,
            t.code,
            t.checked_in_at is not None,
            t.created_at,
        )
        for t in tickets
    ]
    header = [
        "source",
        "name",
        "email",
        "reg_number",
        "ticket_type",
        "ticket_code",
        "attended",
        "registered_at",
    ]
    return csv_response(f"{event.slug}-attendees.csv", header, rows)


def tickets_csv(event: Event) -> HttpResponse:
    from tickets.models import Ticket

    tickets = Ticket.objects.filter(ticket_type__event=event).select_related("order", "ticket_type")
    header = [
        "code",
        "ticket_type",
        "holder_name",
        "guest_name",
        "reg_number",
        "order",
        "order_status",
        "void",
        "checked_in_at",
        "issued_at",
    ]
    rows = [
        (
            t.code,
            t.ticket_type.name,
            t.holder_name,
            t.guest_name,
            t.reg_number,
            t.order.reference,
            t.order.get_status_display(),
            t.is_void,
            t.checked_in_at,
            t.created_at,
        )
        for t in tickets
    ]
    return csv_response(f"{event.slug}-tickets.csv", header, rows)


def payments_csv(event: Event) -> HttpResponse:
    from payments.models import OfflinePayment

    header = [
        "kind",
        "reference",
        "name",
        "email",
        "amount_ugx",
        "status",
        "method_or_provider",
        "provider_ref",
        "paid_or_recorded_at",
        "recorded_by",
    ]
    rows = [
        (
            "Order",
            o.reference,
            o.buyer_name,
            o.email,
            o.total_ugx,
            o.get_status_display(),
            o.provider,
            o.provider_ref,
            o.paid_at,
            "",
        )
        for o in event.orders.all().order_by("created_at")
    ]
    offline = OfflinePayment.objects.filter(event=event) | OfflinePayment.objects.filter(
        order__event=event
    )
    rows += [
        (
            "Offline",
            p.order.reference if p.order_id else "",
            p.roster_entry.full_name if p.roster_entry_id else "",
            "",
            p.amount_ugx,
            p.get_status_display(),
            p.get_method_display(),
            "",
            p.created_at,
            p.recorded_by.full_name,
        )
        for p in offline.distinct()
        .select_related("order", "roster_entry", "recorded_by")
        .order_by("created_at")
    ]
    return csv_response(f"{event.slug}-payments.csv", header, rows)
