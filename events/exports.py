"""Per-event CSV (FR-09): the RSVPs. Organisers of the event and the Super-admin only
(can_view_attendees). Ticket buyers are exported from the ticketing partner's dashboard
(Custospark Events)."""

from __future__ import annotations

from django.http import HttpResponse

from core.csvexport import csv_response

from .models import Event


def attendees_csv(event: Event) -> HttpResponse:
    rows = [(r.name, r.email, r.reg_number, r.attended, r.created_at) for r in event.rsvps.all()]
    header = ["name", "email", "reg_number", "attended", "registered_at"]
    return csv_response(f"{event.slug}-attendees.csv", header, rows)
