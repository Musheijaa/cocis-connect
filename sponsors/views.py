from __future__ import annotations

from django.contrib import messages
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django_ratelimit.decorators import ratelimit

from core.models import SiteSettings
from core.sharing import og_context, share_links
from events.models import EventSeries

from .forms import SponsorEnquiryForm
from .models import Sponsor, SponsorTier
from .services import record_enquiry
from .visibility import partner_list


def _series_from_request(request: HttpRequest) -> EventSeries | None:
    slug = request.GET.get("series") or request.POST.get("series")
    if slug:
        return (
            EventSeries.objects.filter(slug=slug).exclude(kind=EventSeries.Kind.ELECTIONS).first()
        )
    return SiteSettings.load().featured_series


def partners(request: HttpRequest) -> HttpResponse:
    """FR-10 (as changed, PLAN.md Dec 2026): just our partners, no tiers and no enquiry form."""
    series = _series_from_request(request)
    return render(
        request,
        "sponsors/partners.html",
        {
            "series": series,
            "partners": partner_list(series),
            "share": share_links(request.path, "Our partners"),
            **og_context(
                "Partners", "The companies and organisations behind CoCIS student events."
            ),
        },
    )


def profile(request: HttpRequest, slug: str) -> HttpResponse:
    """A partner's profile page; any public, non-exhibitor partner has one."""
    sponsor = get_object_or_404(Sponsor, slug=slug)
    sponsorships = list(
        sponsor.sponsorships.active()
        .exclude(tier__placement=SponsorTier.Placement.DIRECTORY)
        .select_related("tier", "series")
    )
    if not sponsorships:
        raise Http404
    return render(
        request,
        "sponsors/profile.html",
        {
            "sponsor": sponsor,
            "sponsorships": sponsorships,
            **og_context(
                sponsor.name, sponsor.about[:200], sponsor.logo.url if sponsor.logo else ""
            ),
        },
    )


@ratelimit(key="ip", rate="5/h", method="POST", block=True)
def enquire(request: HttpRequest) -> HttpResponse:
    """Exhibitor enquiries for the Career Fair (sponsorship enquiries were removed from the
    public site, PLAN.md Dec 2026)."""
    series = _series_from_request(request)
    form = SponsorEnquiryForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        record_enquiry(form, series)
        messages.success(request, "Thank you! The committee will be in touch soon.")
        target = request.POST.get("next", "")
        if url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}):
            return redirect(target)
        return redirect("sponsors:partners")
    return render(request, "sponsors/enquiry_page.html", {"form": form, "series": series})
