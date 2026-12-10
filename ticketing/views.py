"""Ticketing partner: the signed webhook, a public events feed for the partner, and the
Treasurer's view of the sales."""

from __future__ import annotations

import csv
import json
from typing import Any

from django import forms
from django.contrib import messages
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from accounts.roles import Role, has_role, is_super_admin
from core.audit import audit
from core.permissions import require
from events.models import Event
from events.permissions import can_view_attendees, event_check

from .models import PartnerSale, TicketingLink
from .services import WebhookError, apply_delivery, summary, verify_signature

# --- Permissions -----------------------------------------------------------------------------


def can_connect(user: Any, **_: Any) -> bool:
    """Set up the partner connection: the Treasurer and the Super-admin."""
    return bool(
        user.is_authenticated
        and user.is_active
        and (has_role(user, Role.TREASURER) or is_super_admin(user))
    )


# Buyers' details: the event's own organisers, the Treasurer and the Super-admin (NFR-04).
can_see_sales = event_check(can_view_attendees)


# --- Partner-facing API ----------------------------------------------------------------------


@csrf_exempt
@require_POST
def webhook(request: HttpRequest) -> JsonResponse:
    try:
        verify_signature(request.headers, request.body)
        try:
            payload = json.loads(request.body)
        except ValueError:
            raise WebhookError("Body is not JSON.") from None
        if not isinstance(payload, dict):
            raise WebhookError("Body must be a JSON object.")
        result, sale = apply_delivery(request.headers.get("X-Ticketing-Delivery", ""), payload)
    except WebhookError as e:
        return JsonResponse({"ok": False, "error": str(e)}, status=e.status)
    if result == "applied" and sale is not None:
        audit(
            None,
            "ticketing.sale_received",
            sale,
            changes={"status": sale.status, "paid_ugx": sale.paid_ugx},
        )
    return JsonResponse({"ok": True, "result": result})


@require_GET
def events_feed(request: HttpRequest) -> JsonResponse:
    """Published events the partner sells tickets for: public facts only, no personal data."""
    now = timezone.now()
    links = TicketingLink.objects.select_related("event").filter(
        event__in=Event.objects.published().filter(ends_at__gte=now)
    )
    return JsonResponse(
        {
            "events": [
                {
                    "event_ref": link.partner_event_ref,
                    "slug": link.event.slug,
                    "title": link.event.title,
                    "starts_at": link.event.starts_at.isoformat(),
                    "ends_at": link.event.ends_at.isoformat(),
                    "venue": link.event.venue,
                    "url": request.build_absolute_uri(link.event.get_absolute_url()),
                }
                for link in links
            ]
        }
    )


# --- Committee pages -------------------------------------------------------------------------


class LinkForm(forms.ModelForm):
    class Meta:
        model = TicketingLink
        fields = [
            "partner_event_ref",
            "embed_kind",
            "embed_url",
            "link_url",
            "counting_ticket_types",
        ]
        widgets = {"counting_ticket_types": forms.TextInput()}


@require(can_connect)
def index(request: HttpRequest) -> HttpResponse:
    from django.conf import settings

    events = (
        Event.objects.published().filter(ends_at__gte=timezone.now()).select_related("ticketing")
    )
    rows = []
    for event in events.order_by("starts_at"):
        link = getattr(event, "ticketing", None)
        rows.append({"event": event, "link": link, "summary": summary(link) if link else None})
    return render(
        request,
        "ticketing/index.html",
        {
            "rows": rows,
            "partner": settings.TICKETING_PARTNER_NAME,
            "webhook_ready": bool(settings.TICKETING_WEBHOOK_SECRET),
            "origins": settings.TICKETING_EMBED_ORIGINS,
            "webhook_url": request.build_absolute_uri("/api/ticketing/webhook/"),
        },
    )


@require(can_connect)
def connect(request: HttpRequest, slug: str) -> HttpResponse:
    event = get_object_or_404(Event, slug=slug)
    link = TicketingLink.objects.filter(event=event).first() or TicketingLink(event=event)
    form = LinkForm(request.POST or None, instance=link)
    if request.method == "POST" and form.is_valid():
        form.save()
        audit(request.user, "ticketing.connected", event, changes=form.cleaned_data)
        messages.success(request, f"Ticketing for {event.title} saved.")
        return redirect("ticketing:sales", slug)
    return render(request, "ticketing/connect.html", {"event": event, "form": form, "link": link})


def _sales(request: HttpRequest, event: Event) -> tuple[TicketingLink | None, Any]:
    link = TicketingLink.objects.filter(event=event).first()
    if link is None:
        return None, PartnerSale.objects.none()
    qs = link.sales.all()
    status = request.GET.get("status", "")
    if status in PartnerSale.Status.values:
        qs = qs.filter(status=status)
    return link, qs


@require(can_see_sales)
def sales(request: HttpRequest, slug: str) -> HttpResponse:
    event = get_object_or_404(Event, slug=slug)
    link, qs = _sales(request, event)
    return render(
        request,
        "ticketing/sales.html",
        {
            "event": event,
            "link": link,
            "s": summary(link) if link else None,
            "sales": qs,
            "statuses": PartnerSale.Status.choices,
            "status": request.GET.get("status", ""),
            "can_connect": can_connect(request.user),
        },
    )


@require(can_see_sales)
def export(request: HttpRequest, slug: str) -> HttpResponse:
    event = get_object_or_404(Event, slug=slug)
    _, qs = _sales(request, event)
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{slug}-ticket-sales.csv"'
    w = csv.writer(response)
    w.writerow(["Sale", "Status", "Ticket", "Qty", "Total UGX", "Paid UGX", "Owed UGX", "Buyer",
                "Email", "Phone", "Reg no.", "Updated (EAT)"])  # fmt: skip
    for s in qs:
        w.writerow([s.external_id, s.get_status_display(), s.ticket_type, s.quantity, s.total_ugx,
                    s.paid_ugx, s.owed_ugx, s.buyer_name, s.buyer_email, s.buyer_phone,
                    s.reg_number, timezone.localtime(s.partner_updated_at).strftime("%Y-%m-%d %H:%M")])  # fmt: skip
    audit(request.user, "ticketing.exported", event)
    return response
