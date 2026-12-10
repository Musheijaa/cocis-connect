"""Treasurer finance pages (/manage/finance/, docs/TREASURER_PLAN.md). Treasurer only, except
the second-approval queue, which the Super-admin may also use (decision 2026-12-10)."""

from __future__ import annotations

import csv
from typing import Any

from django.contrib import messages
from django.core.paginator import Paginator
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.roles import Role, has_role, is_super_admin
from core.permissions import require
from events.models import EventSeries

from . import finance
from .finance_forms import OfflinePaymentForm, ReasonForm
from .models import OfflinePayment
from .permissions import is_treasurer
from .services import (
    PaymentRuleError,
    PurchaseError,
    approve_offline_payment,
    can_second_approve,
    record_offline_payment,
    reverse_offline_payment,
)


def can_approve_payments(user: Any, **_: Any) -> bool:
    return bool(
        user.is_authenticated
        and user.is_active
        and (has_role(user, Role.TREASURER) or is_super_admin(user))
    )


def _series(slug: str) -> EventSeries:
    return get_object_or_404(EventSeries, slug=slug)


def default_series() -> EventSeries | None:
    from core.models import SiteSettings

    featured = SiteSettings.load().featured_series
    if featured and featured.kind == EventSeries.Kind.CAREER_WEEK:
        return featured
    return (
        EventSeries.objects.filter(kind=EventSeries.Kind.CAREER_WEEK).order_by("-year").first()
        or EventSeries.objects.order_by("-year").first()
    )


@require(is_treasurer)
def index(request: HttpRequest) -> HttpResponse:
    if slug := request.GET.get("series"):
        return redirect("finance:dashboard", series=_series(slug).slug)
    series = default_series()
    if series is None:
        raise Http404("No series yet.")
    return redirect("finance:dashboard", series=series.slug)


def _all_series() -> list[EventSeries]:
    return list(
        EventSeries.objects.exclude(kind=EventSeries.Kind.ELECTIONS).order_by("-year", "name")
    )


@require(is_treasurer)
def dashboard(request: HttpRequest, series: str) -> HttpResponse:
    s = _series(series)
    return render(
        request,
        "payments/finance/dashboard.html",
        {**finance.dashboard(s), "all_series": _all_series()},
    )


@require(is_treasurer)
def payments(request: HttpRequest, series: str) -> HttpResponse:
    s = _series(series)
    rows = finance.filter_rows(finance.payment_rows(s), request.GET)
    page = Paginator(rows, 50).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(
        request,
        "payments/finance/payments.html",
        {
            "series": s,
            "page": page,
            "count": len(rows),
            "total_counted": sum(r.amount for r in rows if r.counts),
            "methods": [
                ("momo", "Mobile Money"),
                ("cash", "Cash"),
                ("bank", "Bank transfer"),
                ("flutterwave", "Flutterwave"),
            ],
            "statuses": [("paid", "Paid online"), *OfflinePayment.Status.choices],
            "f": request.GET,
            "query": params.urlencode(),
        },
    )


@require(is_treasurer)
def record(request: HttpRequest, series: str) -> HttpResponse:
    s = _series(series)
    initial: dict[str, Any] = {}
    if ref := request.GET.get("donation"):
        initial.update(paid_for="donation", donation_ref=ref)
    elif pk := request.GET.get("sponsorship"):
        initial.update(paid_for="sponsorship", sponsorship=pk)
    form = OfflinePaymentForm(request.POST or None, series=s, initial=initial)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            payment = record_offline_payment(
                actor=request.user,
                amount_ugx=d["amount_ugx"],
                method=d["method"],
                reference=d["reference"],
                received_on=d["received_on"],
                note=d["note"],
                donation=d["donation"],
                sponsorship=d["sponsorship"],
            )
        except (PaymentRuleError, PurchaseError) as exc:
            form.add_error("amount_ugx" if "UGX" in str(exc) else None, str(exc))
        else:
            if payment.status == OfflinePayment.Status.PENDING_APPROVAL:
                messages.warning(
                    request,
                    f"UGX {payment.amount_ugx:,} recorded. It is above the second-approval "
                    "limit, so it counts once another Treasurer or the Super-admin approves it.",
                )
            else:
                messages.success(request, f"UGX {payment.amount_ugx:,} recorded and counted.")
            return redirect(request.POST.get("next") or f"/manage/finance/{s.slug}/payments/")
    return render(
        request,
        "payments/finance/record.html",
        {"series": s, "form": form, "next": request.GET.get("next", "")},
    )


@require(is_treasurer)
def reverse_payment(request: HttpRequest, pk: int) -> HttpResponse:
    payment = get_object_or_404(OfflinePayment, pk=pk)
    form = ReasonForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            reverse_offline_payment(payment, request.user, form.cleaned_data["reason"])
        except PaymentRuleError as exc:
            form.add_error(None, str(exc))
        else:
            messages.success(
                request, f"Payment #{payment.pk} reversed. The reason is in the audit log."
            )
            return redirect(request.POST.get("next") or "finance:index")
    return render(
        request,
        "payments/finance/reverse.html",
        {
            "payment": payment,
            "form": form,
            "label": _label(payment),
            "next": request.GET.get("next", ""),
        },
    )


def _label(p: OfflinePayment) -> str:
    from .services import _target_label

    return _target_label(p)


@require(can_approve_payments)
def approvals(request: HttpRequest) -> HttpResponse:
    pending = (
        OfflinePayment.objects.filter(status=OfflinePayment.Status.PENDING_APPROVAL)
        .select_related("donation", "sponsorship__sponsor", "recorded_by")
        .order_by("created_at")
    )
    rows = [
        {"p": p, "label": _label(p), "can_approve": can_second_approve(request.user, p)}
        for p in pending
    ]
    return render(
        request,
        "payments/finance/approvals.html",
        {"rows": rows, "is_treasurer": is_treasurer(request.user)},
    )


@require(can_approve_payments)
@require_POST
def approve(request: HttpRequest, pk: int) -> HttpResponse:
    payment = get_object_or_404(OfflinePayment, pk=pk)
    try:
        approve_offline_payment(payment, request.user)
    except (PaymentRuleError, PurchaseError) as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"UGX {payment.amount_ugx:,} approved: it now counts.")
    return redirect("finance:approvals")


@require(is_treasurer)
def sponsorships(request: HttpRequest, series: str) -> HttpResponse:
    from sponsors.models import Sponsorship

    s = _series(series)
    items = [
        {
            "sp": sp,
            "paid": finance.sponsorship_paid(sp),
            "balance": max(sp.amount_ugx - finance.sponsorship_paid(sp), 0),
        }
        for sp in Sponsorship.objects.filter(series=s)
        .select_related("sponsor", "tier")
        .order_by("tier__rank", "sponsor__name")
    ]
    return render(
        request,
        "payments/finance/sponsorships.html",
        {
            "series": s,
            "items": items,
            **{
                k: v for k, v in finance.dashboard(s).items() if k.startswith("sp_") or k == "tiers"
            },
        },
    )


# --- CSV exports: UGX as plain integers, times in EAT --------------------------------------------

EXPORTS = ("payments", "donations", "sponsorships")


def _eat(dt: Any) -> str:
    return timezone.localtime(dt).strftime("%Y-%m-%d %H:%M") if dt else ""


@require(is_treasurer)
def export(request: HttpRequest, series: str, kind: str) -> HttpResponse:
    if kind not in EXPORTS:
        raise Http404
    s = _series(series)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{s.slug}-{kind}.csv"'
    w = csv.writer(response)
    if kind == "payments":
        w.writerow(
            [
                "Date (EAT)",
                "Kind",
                "Ref",
                "Name",
                "Phone",
                "Email",
                "Method",
                "Amount (UGX)",
                "Status",
                "Counts",
                "Reference",
                "Note",
            ]
        )
        for r in finance.filter_rows(finance.payment_rows(s), request.GET):
            w.writerow(
                [
                    _eat(r.at),
                    r.kind,
                    r.ref,
                    r.name,
                    r.phone,
                    r.email,
                    r.method,
                    r.amount,
                    r.status,
                    "yes" if r.counts else "no",
                    r.reference,
                    r.note,
                ]
            )
    elif kind == "donations":
        from .models import Donation

        w.writerow(
            [
                "Date (EAT)",
                "Ref",
                "Name",
                "Email",
                "Phone",
                "Amount (UGX)",
                "Status",
                "Provider",
                "Anonymous",
            ]
        )
        for d in Donation.objects.filter(series=s).order_by("created_at"):
            w.writerow(
                [
                    _eat(d.paid_at or d.created_at),
                    d.reference,
                    d.name,
                    d.email,
                    d.phone,
                    d.amount_ugx,
                    d.get_status_display(),
                    d.provider,
                    "yes" if d.is_anonymous else "no",
                ]
            )
    else:  # sponsorships
        from sponsors.models import Sponsorship

        w.writerow(
            ["Sponsor", "Tier", "Status", "Pledged (UGX)", "Paid (UGX)", "Balance (UGX)", "In kind"]
        )
        for sp in (
            Sponsorship.objects.filter(series=s)
            .select_related("sponsor", "tier")
            .order_by("tier__rank")
        ):
            paid = finance.sponsorship_paid(sp)
            w.writerow(
                [
                    sp.sponsor.name,
                    sp.tier.name,
                    sp.get_status_display(),
                    sp.amount_ugx,
                    paid,
                    max(sp.amount_ugx - paid, 0),
                    sp.in_kind_description,
                ]
            )
    return response
