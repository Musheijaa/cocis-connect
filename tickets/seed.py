"""Seed: the Finalists' Dinner tickets from the Dinner poster (Dec 2026): Single 120,000,
Couple 200,000 (admits 2) and Alumni 150,000, open to anyone, payable in installments
(deposits 20,000 / 50,000 / 60,000). All count toward the student contribution target
(user decision). The balance due date is a placeholder until the committee sets one.
Also a small fictional class list for the contribution dashboard."""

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

# (name, price, deposit, admits, description)
DINNER_TICKETS = [
    ("Single", 120_000, 20_000, 1, "One person."),
    ("Couple", 200_000, 50_000, 2, "Two people on one ticket: give both names."),
    ("Alumni", 150_000, 60_000, 1, "For CoCIS alumni."),
]
OLD_PLACEHOLDERS = ["Finalist", "Guest"]  # UGX 0 placeholders (spec §12), now replaced


def seed_tickets(stdout=None) -> None:
    series = EventSeries.objects.filter(slug="career-week-2027").first()
    dinner = series.dinner_event if series else None
    if dinner is None:
        return
    start = timezone.now() - timedelta(days=1)
    # Placeholder: balance due one week before the Dinner, until the committee decides.
    balance_due = dinner.starts_at - timedelta(days=7)
    old = TicketType.objects.filter(event=dinner, name__in=OLD_PLACEHOLDERS)
    old.filter(lines__isnull=True).delete()
    # Ones with orders can't be deleted (orders keep their history): stop selling them.
    old.filter(sales_end__gt=timezone.now()).update(sales_end=timezone.now())
    for name, price, deposit, admits, description in DINNER_TICKETS:
        TicketType.objects.update_or_create(
            event=dinner,
            name=name,
            defaults={
                "description": description,
                "price_ugx": price,
                "admits": admits,
                "installment_deposit_ugx": deposit,
                "min_installment_ugx": deposit,  # TREASURER_PLAN.md Q4
                "balance_due_at": balance_due,
                "sales_start": start,
                "sales_end": dinner.starts_at,
                "max_per_order": 4,
                "counts_toward_contribution": True,
            },
        )
    for name, reg, email in ROSTER:
        ContributionRoster.objects.update_or_create(
            event=dinner, reg_number=reg, defaults={"full_name": name, "email": email}
        )
    if stdout:
        stdout.write(
            "  Dinner tickets (Single, Couple, Alumni; installments) and a 6-person sample "
            "class list"
        )
