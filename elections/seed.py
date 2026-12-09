"""Seed: a CoCIS Decides election as an ordinary published event, with voting details,
3 positions with fictional candidate names, and a debate event in the same series."""

from __future__ import annotations

from datetime import datetime, time, timedelta

from django.utils import timezone

from accounts.models import User
from events.models import Event, EventSeries

from .models import ElectionInfo, ElectionPosition

POSITIONS = [
    ("CoCIS Students' President", ["Nakato Grace", "Okello Samuel", "Atim Joan"]),
    ("Vice President", ["Mugisha Allan", "Namutebi Ruth"]),
    ("General Secretary", ["Kizza Brian", "Auma Patricia"]),
]


def _at(day, hh: int) -> datetime:
    return timezone.make_aware(datetime.combine(day, time(hh)))


def seed_elections(stdout=None) -> None:
    polling = timezone.localdate() + timedelta(days=13)
    year = polling.year
    owner = User.objects.filter(email="treasurer@example.com").first()
    approver = User.objects.filter(email="superadmin@example.com").first()
    if owner is None:
        return
    series, _ = EventSeries.objects.update_or_create(
        slug=f"decides-{year}",
        defaults={
            "name": f"CoCIS Decides {year}",
            "year": year,
            "kind": EventSeries.Kind.ELECTIONS,
            "description": "CoCIS student elections. Fictional sample data.",
        },
    )
    common = {
        "series": series,
        "type": Event.Type.ELECTIONS,
        "status": Event.Status.PUBLISHED,
        "published_at": timezone.now(),
        "owner": owner,
        "approved_by": approver,
    }
    election, _ = Event.objects.update_or_create(
        slug=f"cocis-decides-{year}",
        defaults={
            **common,
            "title": f"CoCIS Decides {year}: polling day",
            "starts_at": _at(polling, 8),
            "ends_at": _at(polling, 17),
            "venue": "CoCIS Block A foyer",
            "summary": "Elect the CoCIS student leaders for the coming year.",
            "body": "Polling is in person. Results are announced by the electoral commission.",
        },
    )
    ElectionInfo.objects.update_or_create(
        event=election,
        defaults={
            "who_can_vote": "All CoCIS undergraduate students with a valid student ID.",
            "how_to_vote": "Vote in person at the CoCIS Block A foyer between 08:00 and 17:00.\n"
            "Bring your student ID. Queue closes at 17:00.",
            "commission_contact": "elections@example.com",
        },
    )
    if not election.election_positions.exists():
        ElectionPosition.objects.bulk_create(
            ElectionPosition(event=election, title=title, candidate_names="\n".join(names), order=i)
            for i, (title, names) in enumerate(POSITIONS)
        )
    debate_start = _at(polling - timedelta(days=4), 14)
    Event.objects.update_or_create(
        slug=f"presidential-debate-{year}",
        defaults={
            **common,
            "title": f"Presidential debate {year}",
            "starts_at": debate_start,
            "ends_at": debate_start + timedelta(hours=2),
            "venue": "CoCIS Main Hall",
            "summary": "Candidates for President answer questions from students.",
        },
    )
    if stdout:
        stdout.write(
            "  Election: polling-day event with 3 positions and 7 candidate names, plus a debate"
        )
