"""Ticket types are managed by the Treasurer only (PLAN.md 2026-12-08), with every change audited."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from core.models import AuditLog
from tickets.models import TicketType
from tickets.tests.factories import make_ticket_type, order_for, paid_event

pytestmark = pytest.mark.django_db


def local(dt) -> str:
    return timezone.localtime(dt).strftime("%Y-%m-%dT%H:%M")


def form_data(event, **extra):
    return {
        "name": "Guest",
        "description": "",
        "price_ugx": "150000",
        "quantity_total": "100",
        "sales_start": local(timezone.now() - timedelta(days=1)),
        "sales_end": local(event.starts_at),
        "max_per_order": "4",
        "admits": "1",
        **extra,
    }


@pytest.mark.parametrize("fixture", ["organiser", "approver", "student"])
def test_only_treasurer(client, request, organiser, fixture):
    event = paid_event(organiser)
    tt = make_ticket_type(event)
    client.force_login(request.getfixturevalue(fixture))
    assert client.get(reverse("tickets_manage:ticket_types")).status_code == 403
    assert (
        client.post(
            reverse("tickets_manage:ticket_type_new", args=[event.slug]), form_data(event)
        ).status_code
        == 403
    )
    assert (
        client.post(
            reverse("tickets_manage:ticket_type_edit", args=[tt.pk]), form_data(event)
        ).status_code
        == 403
    )
    assert (
        client.post(reverse("tickets_manage:ticket_type_delete", args=[tt.pk])).status_code == 403
    )
    assert TicketType.objects.get().price_ugx == 50_000


def test_treasurer_creates_and_edits_with_audit(client, organiser, treasurer):
    event = paid_event(organiser, title="Gala")
    client.force_login(treasurer)
    assert (
        client.post(
            reverse("tickets_manage:ticket_type_new", args=[event.slug]), form_data(event)
        ).status_code
        == 302
    )
    tt = TicketType.objects.get(event=event)
    assert tt.price_ugx == 150_000 and tt.quantity_total == 100
    client.post(
        reverse("tickets_manage:ticket_type_edit", args=[tt.pk]),
        form_data(event, price_ugx="120000"),
    )
    tt.refresh_from_db()
    assert tt.price_ugx == 120_000
    entry = AuditLog.objects.get(action="ticket_type.updated")
    assert entry.actor == treasurer and entry.changes["price_ugx"] == ["150000", "120000"]
    assert AuditLog.objects.filter(action="ticket_type.created").exists()
    assert "UGX 120,000" in client.get(reverse("tickets_manage:ticket_types")).content.decode()


def test_validation(client, organiser, treasurer):
    event = paid_event(organiser)
    client.force_login(treasurer)
    url = reverse("tickets_manage:ticket_type_new", args=[event.slug])
    late = local(event.ends_at + timedelta(hours=1))
    for bad in (
        {"sales_end": late},
        {"sales_end": form_data(event)["sales_start"]},
        {"price_ugx": "-5"},
        {"max_per_order": "0"},
    ):
        assert client.post(url, form_data(event, **bad)).status_code == 200, bad
    assert not TicketType.objects.exists()


def test_quantity_cannot_drop_below_sold_and_sold_types_cannot_be_deleted(
    client, organiser, treasurer
):
    event = paid_event(organiser)
    tt = make_ticket_type(event, quantity_total=10)
    order_for(event, tt, 3)  # pending order holds 3
    client.force_login(treasurer)
    response = client.post(
        reverse("tickets_manage:ticket_type_edit", args=[tt.pk]),
        form_data(event, quantity_total="2"),
    )
    assert "3 are already sold or held" in response.content.decode()
    client.post(reverse("tickets_manage:ticket_type_delete", args=[tt.pk]))
    assert TicketType.objects.filter(pk=tt.pk).exists()


def test_unsold_type_can_be_deleted(client, organiser, treasurer):
    tt = make_ticket_type(paid_event(organiser))
    client.force_login(treasurer)
    client.post(reverse("tickets_manage:ticket_type_delete", args=[tt.pk]))
    assert not TicketType.objects.exists()
    assert AuditLog.objects.filter(action="ticket_type.deleted").exists()
