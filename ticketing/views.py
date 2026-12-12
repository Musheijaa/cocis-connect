"""Ticketing: the Super-admin sets where each event's tickets are sold. Sales, payments and money
reports live on the partner's own dashboard (Custospark Events; user decision 2026-12-12)."""

from __future__ import annotations

from typing import Any

from django import forms
from django.conf import settings
from django.contrib import messages
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.roles import is_super_admin
from core.audit import audit
from core.permissions import require
from events.models import Event

from .models import TicketingLink


def can_connect(user: Any, **_: Any) -> bool:
    return is_super_admin(user)


class LinkForm(forms.ModelForm):
    class Meta:
        model = TicketingLink
        fields = ["link_url"]

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["link_url"].required = True


@require(can_connect)
def index(request: HttpRequest) -> HttpResponse:
    events = (
        Event.objects.published().filter(ends_at__gte=timezone.now()).select_related("ticketing")
    )
    rows = [
        {"event": e, "link": getattr(e, "ticketing", None)} for e in events.order_by("starts_at")
    ]
    return render(
        request,
        "ticketing/index.html",
        {"rows": rows, "partner": settings.TICKETING_PARTNER_NAME},
    )


@require(can_connect)
def connect(request: HttpRequest, slug: str) -> HttpResponse:
    event = get_object_or_404(Event, slug=slug)
    link = TicketingLink.objects.filter(event=event).first() or TicketingLink(event=event)
    if request.method == "POST" and "remove" in request.POST:
        if link.pk:
            link.delete()
            audit(request.user, "ticketing.disconnected", event)
            messages.success(request, f"Ticket buttons for {event.title} switched off.")
        return redirect("ticketing:index")
    form = LinkForm(request.POST or None, instance=link)
    if request.method == "POST" and form.is_valid():
        form.save()
        audit(request.user, "ticketing.connected", event, changes=form.cleaned_data)
        messages.success(request, f"Ticket buttons for {event.title} now open the ticket page.")
        return redirect("ticketing:index")
    return render(request, "ticketing/connect.html", {"event": event, "form": form, "link": link})
