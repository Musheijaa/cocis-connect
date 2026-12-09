"""Public ticket purchase (no login), order status pages and e-tickets."""

from __future__ import annotations

import hmac

from django.contrib import messages
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from django_ratelimit.decorators import ratelimit

from core.models import SiteSettings
from events.models import Event
from payments.providers import ProviderError, get_provider
from payments.services import confirm_payment

from . import installments, services
from .forms import CheckoutForm, PaymentNoticeForm, QuantityForm
from .models import Order, Ticket, TicketType
from .qr import qr_svg


def _buyable_event(slug: str) -> Event:
    event = get_object_or_404(Event, slug=slug)
    if not event.is_public or event.status != Event.Status.PUBLISHED or event.has_ended():
        raise Http404
    return event


def _slots(types: list[TicketType], quantities: dict[int, int]) -> list[TicketType]:
    return [tt for tt in types for _ in range(quantities.get(tt.pk, 0))]


@ratelimit(key="ip", rate="20/h", method="POST", block=True)
def buy(request: HttpRequest, slug: str) -> HttpResponse:
    """Step 1: quantities. Step 2: buyer and holders. Then create the order and start payment."""
    event = _buyable_event(slug)
    types = services.types_on_sale(event)
    ctx = {"event": event, "ticket_types": types, "flyers": list(event.flyers.all())}
    if not types:
        return render(request, "tickets/buy.html", {**ctx, "closed": True})

    step = request.POST.get("step", "quantities")
    qty_form = QuantityForm(request.POST if request.method == "POST" else None, ticket_types=types)
    if request.method != "POST" or not qty_form.is_valid():
        return render(request, "tickets/buy.html", {**ctx, "qty_form": qty_form})

    quantities = qty_form.quantities()
    slots = _slots(types, quantities)
    total = sum(tt.price_ugx for tt in slots)
    checkout = CheckoutForm(request.POST if step == "details" else None, slots=slots)
    ctx.update(
        qty_form=qty_form, quantities=quantities, slots=slots, total=total, checkout=checkout
    )
    if step != "details" or not checkout.is_valid():
        return render(request, "tickets/checkout.html", ctx)

    data = checkout.cleaned_data
    lines = [
        services.LineRequest(
            tt.pk, data[f"holder_{i}"], data.get(f"reg_{i}", ""), data.get(f"guest_{i}", "")
        )
        for i, tt in enumerate(slots)
    ]
    # Installments are recorded by the Treasurer, so they always use the manual provider.
    provider = get_provider("manual" if checkout.installments else None)
    try:
        order = services.create_order(
            event,
            {"name": data["buyer_name"], "email": data["email"], "phone": data["phone"]},
            lines,
            provider_name=provider.name,
            provider_is_online=provider.is_online,
            installments=checkout.installments,
        )
    except services.PurchaseError as exc:
        checkout.add_error(None, str(exc))
        return render(request, "tickets/checkout.html", ctx)
    if order.status == Order.Status.PAID:
        return redirect(order.get_absolute_url())
    return_url = request.build_absolute_uri(reverse("payments:return", args=[provider.name]))
    try:
        started = provider.start(order, return_url)
    except ProviderError as exc:
        Order.objects.filter(pk=order.pk).update(
            status=Order.Status.FAILED, status_note=str(exc)[:255]
        )
        messages.error(request, "We couldn't start the payment. Please try again in a few minutes.")
        return redirect(order.get_absolute_url())
    if started.redirect_url:
        return redirect(started.redirect_url)
    return redirect(order.get_absolute_url())


def _get_order(reference: str, token: str) -> Order:
    order = get_object_or_404(Order.objects.select_related("event"), reference=reference)
    if not hmac.compare_digest(order.access_token, token):
        raise Http404
    return order


@ratelimit(key="ip", rate="20/h", method="POST", block=True)
def order_page(request: HttpRequest, reference: str, token: str) -> HttpResponse:
    order = _get_order(reference, token)
    ctx: dict = {}
    if order.pay_in_installments and order.status in (Order.Status.PENDING, Order.Status.PAID):
        ctx = _installment_context(request, order)
        if isinstance(ctx, HttpResponse):
            return ctx
    return render(
        request,
        "tickets/order.html",
        {
            **ctx,
            "order": order,
            "lines": list(order.lines.select_related("ticket_type")),
            "tickets": list(order.tickets.select_related("ticket_type")),
            "is_manual": order.provider == "manual",
            "instructions": SiteSettings.load().manual_payment_instructions,
            "can_recheck": order.status == Order.Status.PENDING
            and order.provider not in ("manual", "free"),
            "expires_in_minutes": max(
                int((order.expires_at - timezone.now()).total_seconds() // 60), 0
            ),
        },
    )


def _installment_context(request: HttpRequest, order: Order) -> dict | HttpResponse:
    """The ticket reveal, and (while money is still owed) the "I've paid" form."""
    reveal = installments.reveal(order)
    tickets = list(order.tickets.select_related("ticket_type").filter(is_void=False))
    lines = list(order.lines.select_related("ticket_type"))
    cards = (
        [
            {"people": t.people, "ticket_type": t.ticket_type, "ticket": t, "qr": qr_svg(t)}
            for t in tickets
        ]
        if reveal.complete and tickets
        else [
            {
                "people": (
                    f"{ln.holder_name} & {ln.guest_name}" if ln.guest_name else ln.holder_name
                ),
                "ticket_type": ln.ticket_type,
            }
            for ln in lines
        ]
    )
    ctx: dict = {"reveal": reveal, "reveal_cards": cards}
    if order.status != Order.Status.PENDING:
        return ctx
    form = None
    if installments.still_to_report_ugx(order):
        form = PaymentNoticeForm(request.POST if request.method == "POST" else None, order=order)
        if request.method == "POST" and form.is_valid():
            installments.report_payment(
                order,
                amount_ugx=form.cleaned_data["amount_ugx"],
                method=form.cleaned_data["method"],
                transaction_ref=form.cleaned_data["transaction_ref"],
            )
            messages.success(
                request,
                "Thanks! The Treasurer will check your payment, and your ticket grows as soon as "
                "it's confirmed. We'll email you.",
            )
            return redirect(order.get_absolute_url() + "#reveal")
    ctx.update(
        notice_form=form,
        notices=list(order.payment_notices.order_by("-created_at")),
        pending_reported=installments.pending_reported_ugx(order),
    )
    return ctx


@require_POST
@ratelimit(key="ip", rate="30/h", method="POST", block=True)
def order_recheck(request: HttpRequest, reference: str, token: str) -> HttpResponse:
    """'I've paid' button: verify with the provider server-side."""
    order = _get_order(reference, token)
    if order.status == Order.Status.PENDING and order.provider not in ("manual", "free"):
        try:
            outcome = confirm_payment(
                get_provider(order.provider).verify(order.reference), provider=order.provider
            )
        except ProviderError:
            outcome = "error"
        if outcome != "paid" and outcome != "already_paid":
            messages.info(
                request,
                "We haven't received confirmation yet. If you've just paid, try again in a minute.",
            )
    return redirect(order.get_absolute_url())


def ticket_page(request: HttpRequest, code: str) -> HttpResponse:
    ticket = get_object_or_404(
        Ticket.objects.select_related("ticket_type__event", "order"), code=code.upper()
    )
    return render(
        request,
        "tickets/ticket.html",
        {
            "ticket": ticket,
            "event": ticket.ticket_type.event,
            "qr": qr_svg(ticket),
            "valid": not ticket.is_void and ticket.order.status == Order.Status.PAID,
        },
    )


def ticket_pdf(request: HttpRequest, code: str) -> HttpResponse:
    from .pdf import tickets_pdf

    ticket = get_object_or_404(
        Ticket.objects.select_related("ticket_type__event", "order"), code=code.upper()
    )
    if ticket.is_void:
        raise Http404
    response = HttpResponse(tickets_pdf([ticket]), content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="ticket-{ticket.code}.pdf"'
    return response
