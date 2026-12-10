"""Treasurer area: orders, offline payments, refunds, donations, contributions (FR-08)."""

from __future__ import annotations

from django.contrib import messages
from django.db import transaction
from django.db.models import Sum
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.audit import audit
from core.permissions import require
from events.models import Event
from tickets import contributions, installments
from tickets.models import ContributionRoster, Order, PaymentNotice
from tickets.services import PurchaseError, refund_order

from .forms import OfflinePaymentForm, RosterUploadForm
from .models import Donation
from .permissions import is_treasurer
from .services import record_offline_payment


@require(is_treasurer)
def dashboard(request: HttpRequest) -> HttpResponse:
    status = request.GET.get("status", "")
    orders = Order.objects.select_related("event").order_by("-created_at")
    if status in Order.Status.values:
        orders = orders.filter(status=status)
    query = request.GET.get("q", "").strip()
    if query:
        orders = (
            orders.filter(reference__icontains=query)
            | orders.filter(buyer_name__icontains=query)
            | orders.filter(email__icontains=query)
        )
    return render(
        request,
        "payments/manage/dashboard.html",
        {
            "orders": orders[:200],
            "status": status,
            "query": query,
            "statuses": Order.Status.choices,
            "paid_total": Order.objects.filter(status=Order.Status.PAID).aggregate(
                t=Sum("total_ugx")
            )["t"]
            or 0,
            "pending_manual": Order.objects.filter(
                status=Order.Status.PENDING, provider="manual"
            ).count(),
            "donations_total": Donation.objects.filter(status=Donation.Status.PAID).aggregate(
                t=Sum("amount_ugx")
            )["t"]
            or 0,
            "notices": list(
                PaymentNotice.objects.filter(status=PaymentNotice.Status.PENDING)
                .select_related("order__event")
                .order_by("created_at")
            ),
            "contribution_events": Event.objects.filter(
                contribution_target_ugx__isnull=False
            ).order_by("starts_at"),
        },
    )


@require(is_treasurer)
def order_detail(request: HttpRequest, reference: str) -> HttpResponse:
    order = get_object_or_404(Order.objects.select_related("event"), reference=reference)
    form = OfflinePaymentForm(request.POST or None, initial={"amount_ugx": order.total_ugx})
    if request.method == "POST" and form.is_valid():
        try:
            record_offline_payment(
                actor=request.user,
                order=order,
                amount_ugx=form.cleaned_data["amount_ugx"],
                method=form.cleaned_data["method"],
                note=form.cleaned_data["note"],
                allow_oversell=form.cleaned_data["allow_oversell"],
            )
        except PurchaseError as exc:
            form.add_error(None, str(exc))
        else:
            messages.success(request, "Payment recorded.")
            return redirect("payments_manage:order", reference=order.reference)
    return render(
        request,
        "payments/manage/order.html",
        {
            "order": order,
            "form": form,
            "lines": list(order.lines.select_related("ticket_type")),
            "tickets": list(order.tickets.select_related("ticket_type")),
            "payments": list(order.payments.all()),
            "offline": list(order.offline_payments.select_related("recorded_by")),
            "notices": list(
                order.payment_notices.select_related("handled_by").order_by("-created_at")
            ),
        },
    )


def _back(request: HttpRequest, notice: PaymentNotice) -> HttpResponse:
    if request.POST.get("back") == "order":
        return redirect("payments_manage:order", reference=notice.order.reference)
    return redirect("payments_manage:dashboard")


@require_POST
@require(is_treasurer)
def notice_confirm(request: HttpRequest, pk: int) -> HttpResponse:
    notice = get_object_or_404(PaymentNotice.objects.select_related("order"), pk=pk)
    try:
        amount = int(request.POST.get("amount_ugx") or notice.amount_ugx)
    except ValueError:
        amount = 0
    if amount <= 0:
        messages.error(request, "Enter the amount you actually received.")
    else:
        try:
            done = installments.confirm_notice(notice, request.user, amount)
        except PurchaseError as exc:
            messages.error(request, str(exc))
        else:
            if done:
                messages.success(request, f"Confirmed {notice.order.reference}: payment recorded.")
            else:
                messages.info(request, "That payment was already handled.")
    return _back(request, notice)


@require_POST
@require(is_treasurer)
def notice_reject(request: HttpRequest, pk: int) -> HttpResponse:
    notice = get_object_or_404(PaymentNotice.objects.select_related("order"), pk=pk)
    if installments.reject_notice(notice, request.user, request.POST.get("reason", "")):
        messages.success(request, f"Rejected; {notice.order.buyer_name} has been emailed.")
    else:
        messages.info(request, "That payment was already handled.")
    return _back(request, notice)


@require_POST
@require(is_treasurer)
def order_refund(request: HttpRequest, reference: str) -> HttpResponse:
    order = get_object_or_404(Order, reference=reference)
    try:
        refund_order(order, request.user, request.POST.get("note", ""))
    except PurchaseError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(
            request, f"Order {order.reference} marked refunded; its tickets no longer work."
        )
    return redirect("payments_manage:order", reference=order.reference)


@require(is_treasurer)
def donations(request: HttpRequest) -> HttpResponse:
    return render(
        request,
        "payments/manage/donations.html",
        {
            "donations": Donation.objects.select_related("series")[:300],
            "form": OfflinePaymentForm(),
        },
    )


@require_POST
@require(is_treasurer)
def donation_received(request: HttpRequest, reference: str) -> HttpResponse:
    donation = get_object_or_404(Donation, reference=reference)
    form = OfflinePaymentForm(request.POST)
    if form.is_valid() and donation.status != Donation.Status.PAID:
        record_offline_payment(
            actor=request.user,
            donation=donation,
            amount_ugx=form.cleaned_data["amount_ugx"],
            method=form.cleaned_data["method"],
            note=form.cleaned_data["note"],
        )
        messages.success(request, f"Donation {donation.reference} recorded.")
    else:
        messages.error(request, "Couldn't record that payment.")
    return redirect("payments_manage:donations")


@require(is_treasurer)
def contribution_detail(request: HttpRequest, slug: str) -> HttpResponse:
    event = get_object_or_404(Event, slug=slug, contribution_target_ugx__isnull=False)
    upload = (
        RosterUploadForm(request.POST or None, request.FILES or None)
        if request.POST.get("action") == "upload"
        else RosterUploadForm()
    )
    if request.method == "POST" and request.POST.get("action") == "upload" and upload.is_valid():
        rows = upload.cleaned_data["file"]
        with transaction.atomic():
            if upload.cleaned_data["replace"]:
                ContributionRoster.objects.filter(
                    event=event, offline_payments__isnull=True
                ).delete()
            for row in rows:
                ContributionRoster.objects.update_or_create(
                    event=event,
                    reg_number=row["reg_number"],
                    defaults={
                        "full_name": row["full_name"],
                        "email": row["email"],
                        "expected_ugx": row["expected_ugx"],
                    },
                )
            audit(
                request.user,
                "roster.uploaded",
                event,
                changes={"rows": len(rows), "replace": upload.cleaned_data["replace"]},
            )
        messages.success(request, f"Class list updated: {len(rows)} rows.")
        return redirect("payments_manage:contributions", slug=event.slug)
    return render(
        request,
        "payments/manage/contributions.html",
        {
            "event": event,
            "summary": contributions.summary(event),
            "upload": upload,
            "pay_form": OfflinePaymentForm(),
        },
    )


@require_POST
@require(is_treasurer)
def roster_payment(request: HttpRequest, slug: str, pk: int) -> HttpResponse:
    event = get_object_or_404(Event, slug=slug)
    entry = get_object_or_404(ContributionRoster, pk=pk, event=event)
    form = OfflinePaymentForm(request.POST)
    if form.is_valid():
        record_offline_payment(
            actor=request.user,
            roster_entry=entry,
            amount_ugx=form.cleaned_data["amount_ugx"],
            method=form.cleaned_data["method"],
            note=form.cleaned_data["note"],
        )
        messages.success(
            request, f"Recorded {form.cleaned_data['amount_ugx']:,} UGX from {entry.full_name}."
        )
    else:
        messages.error(request, "Enter an amount and method.")
    return redirect("payments_manage:contributions", slug=event.slug)


# --- FR-09 exports (Treasurer: everything) ---------------------------------------------------


@require(is_treasurer)
def export_payments(request: HttpRequest) -> HttpResponse:
    from core.csvexport import csv_response

    from .models import OfflinePayment

    header = [
        "kind",
        "reference",
        "event",
        "name",
        "email",
        "amount_ugx",
        "status",
        "method_or_provider",
        "provider_ref",
        "paid_or_recorded_at",
        "recorded_by",
        "note",
    ]
    rows = [
        (
            "Order",
            o.reference,
            o.event.title,
            o.buyer_name,
            o.email,
            o.total_ugx,
            o.get_status_display(),
            o.provider,
            o.provider_ref,
            o.paid_at,
            "",
            o.status_note,
        )
        for o in Order.objects.select_related("event").order_by("created_at")
    ]
    offline = OfflinePayment.objects.select_related(
        "event", "order__event", "donation", "roster_entry", "recorded_by"
    ).order_by("created_at")
    for p in offline:
        event = p.event or (p.order.event if p.order_id else None)
        ref = p.order.reference if p.order_id else (p.donation.reference if p.donation_id else "")
        name = p.roster_entry.full_name if p.roster_entry_id else ""
        rows.append(
            (
                "Offline",
                ref,
                event.title if event else "",
                name,
                "",
                p.amount_ugx,
                p.get_status_display(),
                p.get_method_display(),
                "",
                p.created_at,
                p.recorded_by.full_name,
                p.note,
            )
        )
    return csv_response("payments.csv", header, rows)


@require(is_treasurer)
def export_donations(request: HttpRequest) -> HttpResponse:
    from core.csvexport import csv_response

    header = [
        "reference",
        "series",
        "name",
        "email",
        "phone",
        "amount_ugx",
        "anonymous",
        "message",
        "status",
        "provider",
        "provider_ref",
        "paid_at",
        "created_at",
    ]
    rows = [
        (
            d.reference,
            d.series.name,
            d.name,
            d.email,
            d.phone,
            d.amount_ugx,
            d.is_anonymous,
            d.message,
            d.get_status_display(),
            d.provider,
            d.provider_ref,
            d.paid_at,
            d.created_at,
        )
        for d in Donation.objects.select_related("series").order_by("created_at")
    ]
    return csv_response("donations.csv", header, rows)
