"""FR-06 RSVP for free events and FR-07 reminders."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from django import forms
from django.db import IntegrityError, transaction
from django.utils import timezone

from core.emails import queue_email
from core.forms import ConsentFormMixin

from .models import RSVP, Event, ReminderSent

REMINDER_WINDOWS: list[tuple[str, timedelta]] = [
    (ReminderSent.Kind.H3, timedelta(hours=3)),
    (ReminderSent.Kind.H48, timedelta(hours=48)),
]


def rsvp_open(event: Event, now: datetime | None = None) -> bool:
    """Free events only (no tickets needed), published, not started yet."""
    now = now or timezone.now()
    return (
        event.status == Event.Status.PUBLISHED
        and not event.is_paid
        and not event.ticket_types.exists()
        and not event.has_started(now)
    )


class RSVPForm(ConsentFormMixin, forms.ModelForm):
    class Meta:
        model = RSVP
        fields = ["name", "email", "reg_number"]
        labels = {"reg_number": "Registration number"}

    def __init__(self, *args, event: Event, **kwargs) -> None:
        self.event = event
        super().__init__(*args, **kwargs)
        self.fields["email"].widget.attrs["autocomplete"] = "email"
        self.fields["name"].widget.attrs["autocomplete"] = "name"

    def clean_email(self) -> str:
        email = self.cleaned_data["email"].strip().lower()
        if RSVP.objects.filter(event=self.event, email__iexact=email).exists():
            raise forms.ValidationError("This email address already has a place at this event.")
        return email


def create_rsvp(form: RSVPForm, user) -> RSVP | None:
    """Saves and emails a confirmation. None if a duplicate slipped past the form (race)."""
    rsvp = form.save(commit=False)
    rsvp.event = form.event
    rsvp.user = user if getattr(user, "is_authenticated", False) else None
    try:
        with transaction.atomic():
            rsvp.save()
    except IntegrityError:
        return None
    queue_email(
        rsvp.email,
        f"You're going: {rsvp.event.title}",
        "events/emails/rsvp_confirmation",
        {"rsvp": rsvp, "event": rsvp.event},
    )
    return rsvp


# --- FR-07 reminders -------------------------------------------------------------------------


@dataclass(frozen=True)
class Recipient:
    email: str
    name: str


def recipients(event: Event) -> list[Recipient]:
    """RSVPs plus buyers of paid, non-void tickets: one reminder per email address."""
    from tickets.models import Order

    seen: dict[str, Recipient] = {}
    for r in event.rsvps.all():
        seen.setdefault(r.email.lower(), Recipient(r.email, r.name))
    paid = Order.objects.filter(event=event, status=Order.Status.PAID, tickets__is_void=False)
    for o in paid.distinct():
        seen.setdefault(o.email.lower(), Recipient(o.email, o.buyer_name))
    return list(seen.values())


def _due_kind(event: Event, now: datetime) -> str | None:
    """The window the event is in now: 3h beats 48h (a late RSVP gets only the nearer one)."""
    for kind, before in REMINDER_WINDOWS:
        if now < event.starts_at <= now + before:
            return kind
    return None


def send_reminders(now: datetime | None = None, events: Iterable[Event] | None = None) -> int:
    """Safe to run every 15 minutes: the unique ReminderSent row is claimed before sending."""
    now = now or timezone.now()
    if events is None:
        events = Event.objects.published().filter(
            starts_at__gt=now, starts_at__lte=now + timedelta(hours=48)
        )
    sent = 0
    for event in events:
        kind = _due_kind(event, now)
        if kind is None:
            continue
        for person in recipients(event):
            try:
                with transaction.atomic():
                    ReminderSent.objects.create(
                        event=event, recipient_email=person.email.lower(), kind=kind
                    )
            except IntegrityError:
                continue
            queue_email(
                person.email,
                f"{'Today' if kind == ReminderSent.Kind.H3 else 'Coming up'}: {event.title}",
                "events/emails/reminder",
                {"event": event, "name": person.name, "kind": kind},
            )
            sent += 1
    return sent
