"""Provider return URL, signed webhooks, and donations."""

from __future__ import annotations

import hmac
import logging

from django.contrib import messages
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django_ratelimit.decorators import ratelimit

from core.models import SiteSettings
from core.sharing import og_context, share_links
from events.models import EventSeries
from programme.context import career_week_context
from tickets.models import Order

from .forms import DonationForm
from .models import Donation
from .providers import PROVIDERS, ProviderError, get_provider
from .services import confirm_payment

logger = logging.getLogger(__name__)


def payment_return(request: HttpRequest, provider: str) -> HttpResponse:
    """The browser comes back from the gateway. We ignore what it claims and verify server-side."""
    if provider not in PROVIDERS or provider == "manual":
        raise Http404
    reference = request.GET.get("tx_ref", "")[:30]
    order = Order.objects.filter(reference=reference).first()
    donation = None if order else Donation.objects.filter(reference=reference).first()
    payable = order or donation
    if payable is None:
        raise Http404
    try:
        confirm_payment(get_provider(provider).verify(reference), provider=provider)
    except ProviderError as exc:
        logger.warning("Verify failed for %s: %s", reference, exc)
        messages.info(request, "We're still waiting for the payment confirmation.")
    return redirect(payable.get_absolute_url())


@csrf_exempt
@require_POST
def webhook(request: HttpRequest, provider: str) -> HttpResponse:
    if provider not in PROVIDERS or provider == "manual":
        raise Http404
    impl = get_provider(provider)
    try:
        result = impl.handle_webhook(request)
    except ProviderError as exc:
        logger.warning("Webhook verify failed: %s", exc)
        return JsonResponse({"status": "retry"}, status=503)  # provider retries later
    if not result.valid_signature:
        return JsonResponse({"status": "invalid signature"}, status=401)
    if result.verify is None:
        return JsonResponse({"status": "ignored"})
    outcome = confirm_payment(result.verify, provider=provider, event_id=result.event_id)
    return JsonResponse({"status": outcome})


def _donation_series(series_slug: str) -> EventSeries:
    return get_object_or_404(
        EventSeries.objects.exclude(kind=EventSeries.Kind.ELECTIONS), slug=series_slug
    )


@ratelimit(key="ip", rate="10/h", method="POST", block=True)
def donate(request: HttpRequest, series_slug: str) -> HttpResponse:
    series = _donation_series(series_slug)
    form = DonationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        provider = get_provider()
        donation = Donation.objects.create(
            series=series,
            name=data["name"],
            email=data["email"].lower(),
            phone=data["phone"],
            amount_ugx=data["amount_ugx"],
            message=data["message"],
            is_anonymous=data["is_anonymous"],
            provider=provider.name,
        )
        try:
            started = provider.start(
                donation,
                request.build_absolute_uri(reverse("payments:return", args=[provider.name])),
            )
        except ProviderError:
            Donation.objects.filter(pk=donation.pk).update(status=Donation.Status.FAILED)
            messages.error(
                request, "We couldn't start the payment. Please try again in a few minutes."
            )
            return redirect(donation.get_absolute_url())
        return redirect(started.redirect_url or donation.get_absolute_url())
    ctx = (
        career_week_context(series, "get_involved")
        if series.kind == EventSeries.Kind.CAREER_WEEK
        else {"series": series}
    )
    ctx.update(
        base_template=(
            "programme/series_base.html"
            if series.kind == EventSeries.Kind.CAREER_WEEK
            else "core/base.html"
        ),
        form=form,
        donors=list(
            series.donations.filter(status=Donation.Status.PAID, is_anonymous=False)
            .exclude(name="")
            .order_by("-paid_at")[:50]
        ),
        share=share_links(request.path, f"Support {series.name}"),
        **og_context(f"Donate · {series.name}", f"Support {series.name}."),
    )
    return render(request, "payments/donate.html", ctx)


def donation_page(request: HttpRequest, reference: str, token: str) -> HttpResponse:
    donation = get_object_or_404(Donation.objects.select_related("series"), reference=reference)
    if not hmac.compare_digest(donation.access_token, token):
        raise Http404
    return render(
        request,
        "payments/donation.html",
        {
            "donation": donation,
            "is_manual": donation.provider == "manual",
            "instructions": SiteSettings.load().manual_payment_instructions,
        },
    )
