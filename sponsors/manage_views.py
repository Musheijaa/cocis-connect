"""Super-admin area for sponsorships, sponsors and enquiries (Treasurer role retired 2026-12-12)."""

from __future__ import annotations

from django.contrib import messages
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.audit import audit
from core.permissions import require
from events.models import EventSeries

from .forms import SponsorForm, SponsorshipForm
from .models import Sponsor, SponsorEnquiry, Sponsorship
from .permissions import can_manage_sponsorships


@require(can_manage_sponsorships)
def sponsorship_list(request: HttpRequest) -> HttpResponse:
    series_list = []
    for series in EventSeries.objects.exclude(kind=EventSeries.Kind.ELECTIONS).order_by(
        "-year", "name"
    ):
        sponsorships = list(
            series.sponsorships.select_related("sponsor", "tier").order_by("tier__rank")
        )
        if sponsorships:
            paid, pledged = series.sponsorships.totals()
            series_list.append(
                {"series": series, "sponsorships": sponsorships, "paid": paid, "pledged": pledged}
            )
    return render(
        request,
        "sponsors/manage/list.html",
        {
            "series_list": series_list,
            "sponsors": Sponsor.objects.all(),
            "open_enquiries": SponsorEnquiry.objects.filter(handled=False).count(),
        },
    )


def _snapshot(sp: Sponsorship) -> dict[str, str]:
    if not sp.pk:
        return {}
    return {
        "sponsor": str(sp.sponsor),
        "series": str(sp.series),
        "tier": str(sp.tier),
        "status": sp.status,
        "amount_ugx": str(sp.amount_ugx),
        "in_kind_description": sp.in_kind_description,
        "allocated_to": str(sp.allocated_to or ""),
        "events": ", ".join(sorted(str(e) for e in sp.events.all())),
    }


def _sponsorship_form(request: HttpRequest, instance: Sponsorship | None) -> HttpResponse:
    instance = instance or Sponsorship(recorded_by=request.user)
    before = _snapshot(instance)
    form = SponsorshipForm(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            saved = form.save()
            after = _snapshot(saved)
            changes = {
                k: [before.get(k, ""), v] for k, v in after.items() if before.get(k, "") != v
            }
            audit(
                request.user,
                "sponsorship.created" if not before else "sponsorship.changed",
                saved,
                changes=changes,
            )
        messages.success(request, f"Saved: {saved}.")
        return redirect("sponsors_manage:list")
    return render(
        request,
        "sponsors/manage/form.html",
        {
            "form": form,
            "heading": "Edit sponsorship" if instance.pk else "Record a sponsorship",
        },
    )


@require(can_manage_sponsorships)
def sponsorship_create(request: HttpRequest) -> HttpResponse:
    return _sponsorship_form(request, None)


@require(can_manage_sponsorships)
def sponsorship_edit(request: HttpRequest, pk: int) -> HttpResponse:
    return _sponsorship_form(request, get_object_or_404(Sponsorship, pk=pk))


def _sponsor_form(request: HttpRequest, instance: Sponsor | None) -> HttpResponse:
    form = SponsorForm(request.POST or None, request.FILES or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        sponsor = form.save()
        messages.success(request, f"Saved {sponsor.name}.")
        return redirect("sponsors_manage:list")
    return render(
        request,
        "sponsors/manage/form.html",
        {
            "form": form,
            "heading": f"Edit {instance.name}" if instance else "Add a sponsor",
            "multipart": True,
        },
    )


@require(can_manage_sponsorships)
def sponsor_create(request: HttpRequest) -> HttpResponse:
    return _sponsor_form(request, None)


@require(can_manage_sponsorships)
def sponsor_edit(request: HttpRequest, slug: str) -> HttpResponse:
    return _sponsor_form(request, get_object_or_404(Sponsor, slug=slug))


@require(can_manage_sponsorships)
def enquiries(request: HttpRequest) -> HttpResponse:
    return render(
        request,
        "sponsors/manage/enquiries.html",
        {
            "enquiries": SponsorEnquiry.objects.select_related("tier_interest", "series")[:300],
        },
    )


@require_POST
@require(can_manage_sponsorships)
def enquiry_toggle(request: HttpRequest, pk: int) -> HttpResponse:
    enquiry = get_object_or_404(SponsorEnquiry, pk=pk)
    enquiry.handled = not enquiry.handled
    enquiry.save(update_fields=["handled", "updated_at"])
    return redirect("sponsors_manage:enquiries")
