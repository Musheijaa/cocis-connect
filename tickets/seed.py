"""Seed: Finalist and Guest tickets for the Finalists' Dinner at UGX 0 (spec §12 placeholders),
and a small fictional class list for the contribution dashboard."""

from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from events.models import EventSeries

from .models import ContributionRoster, TicketType

ROSTER = [
    ("Amani Kato", "23/U/0001", "student@example.com"),
    ("Brenda Nakato", "23/U/0002", ""),
    ("Collins Okello", "23/U/0003", ""),
    ("Diana Achieng", "23/U/0004", ""),
    ("Elijah Mugisha", "23/U/0005", ""),
    ("Faith Atim", "23/U/0006", ""),
]


def seed_tickets(stdout=None) -> None:
    series = EventSeries.objects.filter(slug="career-week-2027").first()
    dinner = series.dinner_event if series else None
    if dinner is None:
        return
    start = timezone.now() - timedelta(days=1)
    TicketType.objects.update_or_create(
        event=dinner,
        name="Finalist",
        defaults={
            "description": "For members of the Class of 2027. One per registration number.",
            "price_ugx": 0,
            "sales_start": start,
            "sales_end": dinner.starts_at,
            "max_per_order": 1,
            "requires_reg_number": True,
            "counts_toward_contribution": True,
        },
    )
    TicketType.objects.update_or_create(
        event=dinner,
        name="Guest",
        defaults={
            "description": "Family, friends and industry guests.",
            "price_ugx": 0,
            "quantity_total": 150,
            "sales_start": start,
            "sales_end": dinner.starts_at,
            "max_per_order": 4,
        },
    )
    for name, reg, email in ROSTER:
        ContributionRoster.objects.update_or_create(
            event=dinner, reg_number=reg, defaults={"full_name": name, "email": email}
        )
    if stdout:
        stdout.write("  Dinner tickets (Finalist, Guest) and a 6-person sample class list")
