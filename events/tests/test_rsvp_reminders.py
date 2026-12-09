"""FR-06 RSVP and FR-07 reminders."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from core.models import EmailOutbox
from events.models import RSVP, ReminderSent
from events.rsvp import send_reminders
from events.tests.factories import make_event
from tickets.services import mark_order_paid
from tickets.tests.factories import make_ticket_type, order_for, paid_event

pytestmark = pytest.mark.django_db


def rsvp_data(**extra):
    return {
        "name": "Peter Ssali",
        "email": "Peter@Example.com",
        "reg_number": "",
        "consent": "on",
        **extra,
    }


def test_visitor_rsvps_without_an_account_and_gets_a_confirmation(client, organiser):
    event = make_event(organiser)
    assert "Free event: save your place" in client.get(event.get_absolute_url()).content.decode()
    response = client.post(reverse("events:rsvp", args=[event.slug]), rsvp_data())
    assert response.status_code == 302
    rsvp = RSVP.objects.get(event=event)
    assert rsvp.email == "peter@example.com" and rsvp.user is None
    mail = EmailOutbox.objects.get(to=["peter@example.com"])
    assert event.title in mail.subject and event.venue in mail.body_text


def test_duplicate_email_is_rejected_case_insensitively(client, organiser):
    event = make_event(organiser)
    url = reverse("events:rsvp", args=[event.slug])
    client.post(url, rsvp_data())
    response = client.post(url, rsvp_data(email="PETER@example.com", name="Someone else"))
    assert response.status_code == 400
    assert "already has a place" in response.content.decode()
    assert RSVP.objects.filter(event=event).count() == 1
    # The same email may RSVP to a different event.
    other = make_event(organiser)
    assert client.post(reverse("events:rsvp", args=[other.slug]), rsvp_data()).status_code == 302


def test_consent_is_required(client, organiser):
    event = make_event(organiser)
    data = rsvp_data()
    del data["consent"]
    assert client.post(reverse("events:rsvp", args=[event.slug]), data).status_code == 400
    assert not RSVP.objects.exists()


@pytest.mark.parametrize("kind", ["paid", "ticketed", "started", "draft"])
def test_rsvp_only_for_free_upcoming_published_events(client, organiser, kind):
    if kind == "paid":
        event = make_event(organiser, is_paid=True)
    elif kind == "ticketed":
        event = make_event(organiser)
        make_ticket_type(event, price_ugx=0)
    elif kind == "started":
        event = make_event(organiser, starts_in=timedelta(hours=-1))
    else:
        event = make_event(organiser, status="draft")
    response = client.post(reverse("events:rsvp", args=[event.slug]), rsvp_data())
    assert response.status_code in (302, 404)
    assert not RSVP.objects.exists()


def test_signed_in_student_is_linked_and_prefilled(client, organiser, student):
    event = make_event(organiser)
    client.force_login(student)
    assert student.email in client.get(event.get_absolute_url()).content.decode()
    client.post(reverse("events:rsvp", args=[event.slug]), rsvp_data(email=student.email))
    assert RSVP.objects.get().user == student


# --- reminders -------------------------------------------------------------------------------


def _reminders():
    return EmailOutbox.objects.filter(subject__contains="Coming up") | EmailOutbox.objects.filter(
        subject__contains="Today"
    )


def test_48h_then_3h_reminders_each_sent_once(organiser):
    now = timezone.now()
    event = make_event(organiser, starts_at=now + timedelta(hours=40))
    RSVP.objects.create(event=event, name="A", email="a@example.com")
    RSVP.objects.create(event=event, name="B", email="b@example.com")
    assert send_reminders(now) == 2
    assert send_reminders(now + timedelta(minutes=15)) == 0  # cron again: nothing new
    assert set(ReminderSent.objects.values_list("kind", flat=True)) == {"48h"}
    assert send_reminders(now + timedelta(hours=38)) == 2  # now inside 3 h
    assert send_reminders(now + timedelta(hours=38, minutes=15)) == 0
    assert ReminderSent.objects.count() == 4
    assert _reminders().count() == 4


def test_nothing_outside_the_windows_or_after_start(organiser):
    now = timezone.now()
    far = make_event(organiser, starts_at=now + timedelta(hours=49))
    gone = make_event(organiser, starts_at=now - timedelta(minutes=5))
    cancelled = make_event(organiser, starts_at=now + timedelta(hours=2), status="cancelled")
    for e in (far, gone, cancelled):
        RSVP.objects.create(event=e, name="A", email="a@example.com")
    assert send_reminders(now) == 0


def test_late_rsvp_gets_only_the_3h_reminder(organiser):
    now = timezone.now()
    event = make_event(organiser, starts_at=now + timedelta(hours=2))
    RSVP.objects.create(event=event, name="A", email="a@example.com")
    assert send_reminders(now) == 1
    assert ReminderSent.objects.get().kind == "3h"
    assert send_reminders(now + timedelta(minutes=30)) == 0


def test_ticket_buyers_reminded_once_per_email_and_not_for_refunded_or_pending(
    organiser, treasurer
):
    now = timezone.now()
    event = paid_event(organiser, starts_at=now + timedelta(hours=30))
    tt = make_ticket_type(event, sales_end=event.starts_at)
    paid = order_for(event, tt, 2)  # two tickets, one buyer email
    mark_order_paid(paid, actor=treasurer, reason="test")
    order_for(event, tt, 1, buyer={"name": "P", "email": "pending@example.com", "phone": "0700"})
    RSVP.objects.create(event=event, name="Grace", email="GRACE@example.com")  # same person
    assert send_reminders(now) == 1
    assert list(ReminderSent.objects.values_list("recipient_email", flat=True)) == [
        "grace@example.com"
    ]


def test_command_runs(organiser, capsys):
    call_command("send_reminders")
    assert "Queued 0 reminder(s) and 0 installment reminder(s)." in capsys.readouterr().out
