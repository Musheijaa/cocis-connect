"""Treasurer area: donations and their exports (FR-08, FR-09). Ticket money is handled by the
ticketing partner (ticketing app)."""

from __future__ import annotations

from django.contrib import messages
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.permissions import require

from .forms import OfflinePaymentForm
from .models import Donation
from .permissions import is_treasurer
from .services import record_offline_payment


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


# --- FR-09 exports (Treasurer: everything) ---------------------------------------------------


@require(is_treasurer)
def export_payments(request: HttpRequest) -> HttpResponse:
    """Offline payments (donations and sponsorships) recorded by the Treasurers."""
    from core.csvexport import csv_response

    from .models import OfflinePayment

    header = ["reference", "for", "amount_ugx", "status", "method", "received_on",
              "recorded_at", "recorded_by", "note"]  # fmt: skip
    rows = [
        (
            p.donation.reference if p.donation_id else f"SP-{p.sponsorship_id}",
            "Donation" if p.donation_id else f"Sponsorship: {p.sponsorship.sponsor.name}",
            p.amount_ugx,
            p.get_status_display(),
            p.get_method_display(),
            p.received_on,
            p.created_at,
            p.recorded_by.full_name,
            p.reason or p.note,
        )
        for p in OfflinePayment.objects.select_related(
            "donation", "sponsorship__sponsor", "recorded_by"
        ).order_by("created_at")
    ]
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
