"""Organiser area for events (FR-16) and the approval queue (FR-17)."""

from __future__ import annotations

from django.contrib import messages
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from core.audit import audit
from core.permissions import require

from . import permissions as perms
from . import services
from .forms import EventForm, ProgrammeItemFormSet, ReasonForm
from .models import Event


@require(perms.can_create_event)
def event_list(request: HttpRequest) -> HttpResponse:
    events = Event.objects.managed_by(request.user).select_related("series").order_by("-starts_at")
    groups = {
        status: [e for e in events if e.status == status] for status, _ in Event.Status.choices
    }
    return render(
        request,
        "events/manage/event_list.html",
        {
            "groups": [(Event.Status(s).label, s, evs) for s, evs in groups.items()],
            "has_events": bool(events),
            "can_approve": perms.can_approve_events(request.user),
        },
    )


def _field_changes(form: EventForm) -> dict[str, list[str]]:
    """Old and new values of each changed field, for the audit log."""
    changes: dict[str, list[str]] = {}
    for name in form.changed_data:
        old = form.initial.get(name)
        new = form.cleaned_data.get(name)
        if hasattr(old, "__iter__") and not isinstance(old, str):  # M2M
            old = sorted(str(getattr(o, "pk", o)) for o in old)
            new = sorted(str(getattr(o, "pk", o)) for o in (new or []))
        changes[name] = [str(old if old is not None else ""), str(new if new is not None else "")]
    return changes


def _save_event_form(request: HttpRequest, event: Event | None) -> HttpResponse:
    instance = event or Event(owner=request.user)
    form = EventForm(
        request.POST or None, request.FILES or None, instance=instance, user=request.user
    )
    formset = ProgrammeItemFormSet(request.POST or None, instance=instance, prefix="programme")
    if request.method == "POST" and form.is_valid() and formset.is_valid():
        with transaction.atomic():
            is_new = instance.pk is None
            changes = _field_changes(form)
            saved = form.save()
            formset.instance = saved
            formset.save()
            if formset.has_changed():
                changes["programme"] = ["edited", "edited"]
            audit(
                request.user,
                "event.created" if is_new else "event.edited",
                saved,
                changes={"status": saved.status, "fields": changes},
            )
        if saved.status == Event.Status.PUBLISHED:
            messages.success(request, "Saved. The changes are live on the event page.")
        else:
            messages.success(
                request, "Saved as a draft." if saved.status == Event.Status.DRAFT else "Saved."
            )
        return redirect("events_manage:list")
    return render(
        request,
        "events/manage/event_form.html",
        {"form": form, "formset": formset, "event": event},
    )


@require(perms.can_create_event)
def event_create(request: HttpRequest) -> HttpResponse:
    return _save_event_form(request, None)


@require(perms.event_check(perms.can_edit_event))
def event_edit(request: HttpRequest, slug: str) -> HttpResponse:
    return _save_event_form(request, get_object_or_404(Event, slug=slug))


def _transition(
    request: HttpRequest, slug: str, action, success: str, redirect_to: str = "events_manage:list"
) -> HttpResponse:
    event = get_object_or_404(Event, slug=slug)
    try:
        action(event, request.user)
    except services.TransitionError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, success.format(title=event.title))
    return redirect(redirect_to)


@require_POST
@require(perms.event_check(perms.can_submit_event))
def event_submit(request: HttpRequest, slug: str) -> HttpResponse:
    return _transition(request, slug, services.submit, "“{title}” was sent for approval.")


@require_POST
@require(perms.event_check(perms.can_withdraw_event))
def event_withdraw(request: HttpRequest, slug: str) -> HttpResponse:
    return _transition(request, slug, services.withdraw, "“{title}” is back to draft.")


@require(perms.event_check(perms.can_cancel_event))
def event_cancel(request: HttpRequest, slug: str) -> HttpResponse:
    event = get_object_or_404(Event, slug=slug)
    form = ReasonForm(
        request.POST or None, required=False, label="Reason (shown on the event page)"
    )
    if request.method == "POST" and form.is_valid():
        services.cancel(event, request.user, form.cleaned_data["reason"])
        messages.success(request, f"“{event.title}” was cancelled.")
        return redirect("events_manage:list")
    return render(
        request,
        "events/manage/reason_form.html",
        {
            "event": event,
            "form": form,
            "heading": "Cancel event",
            "button": "Cancel this event",
            "danger": True,
        },
    )


@require(perms.can_approve_events)
def approvals(request: HttpRequest) -> HttpResponse:
    pending = (
        Event.objects.filter(status=Event.Status.PENDING)
        .select_related("owner", "series")
        .order_by("starts_at")
    )
    return render(request, "events/manage/approvals.html", {"pending": pending})


@require_POST
@require(perms.can_approve_events)
def event_approve(request: HttpRequest, slug: str) -> HttpResponse:
    return _transition(
        request, slug, services.approve, "“{title}” is published.", "events_manage:approvals"
    )


@require(perms.can_approve_events)
def event_reject(request: HttpRequest, slug: str) -> HttpResponse:
    event = get_object_or_404(Event, slug=slug, status=Event.Status.PENDING)
    form = ReasonForm(request.POST or None, label="What needs to change?")
    if request.method == "POST" and form.is_valid():
        services.reject(event, request.user, form.cleaned_data["reason"])
        messages.success(request, f"“{event.title}” was sent back to the organisers.")
        return redirect("events_manage:approvals")
    return render(
        request,
        "events/manage/reason_form.html",
        {
            "event": event,
            "form": form,
            "heading": "Reject event",
            "back_url": reverse("events_manage:approvals"),
            "button": "Reject and notify organisers",
        },
    )


# --- FR-13 announcements ---------------------------------------------------------------------


@require(perms.event_check(perms.is_event_organiser))
def announcements(request: HttpRequest, slug: str, pk: int | None = None) -> HttpResponse:
    """List, create and edit the event's announcements (organisers of this event only)."""
    from .forms import AnnouncementForm
    from .models import Announcement

    event = get_object_or_404(Event, slug=slug)
    instance = get_object_or_404(Announcement, pk=pk, event=event) if pk else None
    form = AnnouncementForm(request.POST or None, request.FILES or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        item = form.save(commit=False)
        item.event = event
        item.save()
        messages.success(request, "Announcement saved.")
        return redirect("events_manage:announcements", slug=event.slug)
    return render(
        request,
        "events/manage/announcements.html",
        {"event": event, "form": form, "editing": instance, "items": event.announcements.all()},
    )


@require_POST
@require(perms.event_check(perms.is_event_organiser))
def announcement_delete(request: HttpRequest, slug: str, pk: int) -> HttpResponse:
    from .models import Announcement

    get_object_or_404(Announcement, pk=pk, event__slug=slug).delete()
    messages.success(request, "Announcement deleted.")
    return redirect("events_manage:announcements", slug=slug)


# --- Attendees and FR-09 exports ---------------------------------------------------------------


@require(perms.event_check(perms.can_view_attendees))
def attendees(request: HttpRequest, slug: str) -> HttpResponse:
    from ticketing.models import PartnerSale
    from ticketing.services import LIVE

    event = get_object_or_404(Event, slug=slug)
    # Ticket buyers as reported by the ticketing partner (we sell no tickets ourselves).
    tickets = PartnerSale.objects.filter(link__event=event, status__in=LIVE).order_by("buyer_name")
    return render(
        request,
        "events/manage/attendees.html",
        {"event": event, "rsvps": event.rsvps.all(), "tickets": tickets},
    )


@require_POST
@require(perms.event_check(perms.can_view_attendees))
def rsvp_attended(request: HttpRequest, slug: str, pk: int) -> HttpResponse:
    from .models import RSVP

    rsvp = get_object_or_404(RSVP, pk=pk, event__slug=slug)
    rsvp.attended = request.POST.get("attended") == "1"
    rsvp.save(update_fields=["attended", "updated_at"])
    return redirect("events_manage:attendees", slug=slug)


EXPORTS = {"attendees": "attendees_csv"}


@require(perms.event_check(perms.can_view_attendees))
def export(request: HttpRequest, slug: str, kind: str) -> HttpResponse:
    from django.http import Http404

    from . import exports

    if kind not in EXPORTS:
        raise Http404
    event = get_object_or_404(Event, slug=slug)
    audit(request.user, "export.downloaded", event, changes={"kind": kind})
    return getattr(exports, EXPORTS[kind])(event)
