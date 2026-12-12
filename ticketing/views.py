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

from .models import InstalmentPayment, PartnerSale, TicketingLink
from .services import WebhookError, apply_delivery, record_instalment, summary, verify_signature
from .sync import CustosparkError, is_configured, sync_link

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
    """Custospark: their event slug (for the API) and their ticket page (for the buttons)."""

    class Meta:
        model = TicketingLink
        fields = ["partner_event_ref", "link_url", "counting_ticket_types"]
        labels = {
            "partner_event_ref": "Custospark event slug",
            "link_url": "Custospark ticket page",
        }
        help_texts = {
            "partner_event_ref": "The event's slug on Custospark, e.g. cocis-dinner-2027. Orders "
            "are pulled by it.",
            "link_url": "The address of the Dinner's page on events.custospark.com. Every "
            "Reserve your seat button opens it.",
            "counting_ticket_types": "Ticket type names as on Custospark, separated by commas. "
            "Empty: every ticket counts.",
        }
        widgets = {"counting_ticket_types": forms.TextInput()}

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["link_url"].required = True


class InstalmentSaleForm(forms.Form):
    """A buyer paying the committee in parts (Custospark has no part-payments)."""

    buyer_name = forms.CharField(max_length=150)
    buyer_phone = forms.CharField(max_length=40)
    buyer_email = forms.EmailField(required=False)
    reg_number = forms.CharField(label="Reg. number", max_length=40, required=False)
    ticket_type = forms.CharField(max_length=100, help_text="As on the flyer, e.g. Single.")
    quantity = forms.IntegerField(min_value=1, max_value=20, initial=1)
    total_ugx = forms.IntegerField(label="Full price (UGX)", min_value=1)
    first_payment_ugx = forms.IntegerField(label="First payment (UGX)", min_value=1)
    method = forms.ChoiceField(choices=InstalmentPayment.Method.choices)
    received_on = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    consent = forms.BooleanField(
        label="The buyer agreed that we keep these details for the guest list and their balance."
    )

    def clean(self) -> dict[str, Any]:
        data = super().clean()
        first, total = data.get("first_payment_ugx"), data.get("total_ugx")
        if first and total and first > total:
            self.add_error("first_payment_ugx", "More than the full price.")
        return data


class InstalmentForm(forms.Form):
    amount_ugx = forms.IntegerField(label="Amount (UGX)", min_value=1)
    method = forms.ChoiceField(choices=InstalmentPayment.Method.choices)
    received_on = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    note = forms.CharField(max_length=200, required=False)

    def __init__(self, *args: Any, owed: int = 0, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.owed = owed

    def clean_amount_ugx(self) -> int:
        amount = self.cleaned_data["amount_ugx"]
        if amount > self.owed:
            raise forms.ValidationError(f"Only UGX {self.owed:,} is still owed.")
        return amount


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
            "api_ready": is_configured(),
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
            "api_ready": is_configured(),
        },
    )


@require(can_see_sales)
@require_POST
def sync_now(request: HttpRequest, slug: str) -> HttpResponse:
    event = get_object_or_404(Event, slug=slug)
    link = get_object_or_404(TicketingLink, event=event)
    try:
        result = sync_link(link)
    except CustosparkError as e:
        messages.error(request, str(e))
    else:
        audit(request.user, "ticketing.synced", event, changes={"result": str(result)})
        messages.success(request, f"Synced with Custospark: {result}.")
    return redirect("ticketing:sales", slug)


@require(can_connect)
def instalment_new(request: HttpRequest, slug: str) -> HttpResponse:
    event = get_object_or_404(Event, slug=slug)
    link = get_object_or_404(TicketingLink, event=event)
    form = InstalmentSaleForm(request.POST or None, initial={"received_on": timezone.localdate()})
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        sale = PartnerSale.objects.create(
            link=link,
            source=PartnerSale.Source.INSTALMENTS,
            external_id=f"INST-{timezone.now():%y%m%d%H%M%S%f}",
            status=PartnerSale.Status.PENDING,
            ticket_type=d["ticket_type"],
            quantity=d["quantity"],
            total_ugx=d["total_ugx"],
            buyer_name=d["buyer_name"],
            buyer_email=d["buyer_email"],
            buyer_phone=d["buyer_phone"],
            reg_number=d["reg_number"],
            partner_updated_at=timezone.now(),
        )
        record_instalment(sale, d["first_payment_ugx"], d["method"], d["received_on"], "",
                          request.user)  # fmt: skip
        sale.refresh_from_db()
        audit(request.user, "ticketing.instalments_started", sale,
              changes={"total_ugx": sale.total_ugx, "paid_ugx": sale.paid_ugx})  # fmt: skip
        messages.success(request, f"Instalment plan for {sale.buyer_name} saved.")
        return redirect("ticketing:instalment", slug, sale.pk)
    return render(request, "ticketing/instalment_new.html", {"event": event, "form": form})


@require(can_see_sales)
def instalment(request: HttpRequest, slug: str, pk: int) -> HttpResponse:
    event = get_object_or_404(Event, slug=slug)
    sale = get_object_or_404(
        PartnerSale, pk=pk, link__event=event, source=PartnerSale.Source.INSTALMENTS
    )
    may_record = can_connect(request.user)
    form = InstalmentForm(
        request.POST if request.method == "POST" and may_record else None,
        owed=sale.owed_ugx,
        initial={"received_on": timezone.localdate()},
    )
    if request.method == "POST" and may_record and form.is_valid():
        d = form.cleaned_data
        record_instalment(sale, d["amount_ugx"], d["method"], d["received_on"], d["note"],
                          request.user)  # fmt: skip
        sale.refresh_from_db()
        audit(request.user, "ticketing.instalment_paid", sale,
              changes={"amount_ugx": d["amount_ugx"], "paid_ugx": sale.paid_ugx})  # fmt: skip
        messages.success(request, f"UGX {d['amount_ugx']:,} recorded.")
        return redirect("ticketing:instalment", slug, sale.pk)
    return render(
        request,
        "ticketing/instalment.html",
        {"event": event, "sale": sale, "form": form if may_record else None,
         "payments": sale.instalments.select_related("recorded_by")},  # fmt: skip
    )


@require(can_see_sales)
def export(request: HttpRequest, slug: str) -> HttpResponse:
    event = get_object_or_404(Event, slug=slug)
    _, qs = _sales(request, event)
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{slug}-ticket-sales.csv"'
    w = csv.writer(response)
    w.writerow(["Sale", "Source", "Status", "Ticket", "Qty", "Total UGX", "Paid UGX", "Owed UGX", "Buyer",
                "Email", "Phone", "Reg no.", "Updated (EAT)"])  # fmt: skip
    for s in qs:
        w.writerow([s.external_id, s.get_source_display() + (" (TEST)" if s.is_test else ""),
                    s.get_status_display(), s.ticket_type, s.quantity, s.total_ugx,
                    s.paid_ugx, s.owed_ugx, s.buyer_name, s.buyer_email, s.buyer_phone,
                    s.reg_number, timezone.localtime(s.partner_updated_at).strftime("%Y-%m-%d %H:%M")])  # fmt: skip
    audit(request.user, "ticketing.exported", event)
    return response
