"""Seed: the Career Week 2027 series (spec §2) and a few fictional sample events.

Start/end times of the Fair and Dinner are placeholders: the spec fixes only the dates.
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from django.utils import timezone

from accounts.models import User
from core.models import SiteSettings

from .models import Event, EventSeries, ProgrammeItem

EAT = ZoneInfo("Africa/Kampala")


def eat(y: int, m: int, d: int, hh: int, mm: int = 0) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=EAT)


def _event(slug: str, **fields) -> Event:
    event = Event.objects.filter(slug=slug).first() or Event(slug=slug)
    co = fields.pop("co_organisers", [])
    for key, value in fields.items():
        setattr(event, key, value)
    event.full_clean(exclude=["slug"])
    event.save()
    if co:
        event.co_organisers.set(co)
    return event


def _programme(event: Event, rows: list[tuple[datetime, datetime | None, str, str, str]]) -> None:
    event.programme_items.all().delete()
    ProgrammeItem.objects.bulk_create(
        ProgrammeItem(event=event, starts_at=s, ends_at=e, title=t, location=loc, speaker=sp)
        for s, e, t, loc, sp in rows
    )


def seed_events(stdout=None) -> None:
    # Two sample accounts only: the Treasurer (an organiser too) owns every sample event and
    # the Super-admin is recorded as approving them.
    treasurer = User.objects.get(email="treasurer@example.com")
    organiser = organiser2 = treasurer
    approver = User.objects.get(email="superadmin@example.com")
    published = {
        "status": Event.Status.PUBLISHED,
        "approved_by": approver,
        "published_at": timezone.now(),
    }

    series, _ = EventSeries.objects.update_or_create(
        slug="career-week-2027",
        defaults={
            "name": "CoCIS Career Week 2027",
            "kind": EventSeries.Kind.CAREER_WEEK,
            "year": 2027,
            "description": (
                "Two days, one journey: student projects and pitching at the Career Fair on "
                "Thursday, then awards for the Class of 2027 at the Finalists' Dinner and "
                "Industry Connect on Saturday."
            ),
            "theme_color": "#1e40af",
        },
    )

    fair = _event(
        "career-fair-2027",
        series=series,
        order_in_series=1,
        title="CoCIS Career Fair 2027",
        type=Event.Type.CAREER,
        audience=Event.Audience.ALL,
        starts_at=eat(2027, 3, 18, 9),
        ends_at=eat(2027, 3, 18, 17),
        venue="CoCIS, Makerere University",
        map_url="https://maps.google.com/?q=College+of+Computing+and+Information+Sciences+Makerere",
        summary="Student project showcase, pitching and employer exhibitors.",
        body=(
            "Final-year teams show their projects and pitch to a panel from industry. "
            "Employers exhibit, meet students and talk about internships and jobs.\n\n"
            "Open to all CoCIS students, lecturers, sponsors and industry guests."
        ),
        owner=organiser,
        co_organisers=[treasurer],
        is_paid=False,
        budget_ugx=25_690_500,
        sponsorship_target_ugx=25_690_500,
        **published,
    )
    _programme(
        fair,
        [
            (
                eat(2027, 3, 18, 9),
                eat(2027, 3, 18, 9, 30),
                "Arrival and registration",
                "Main foyer",
                "",
            ),
            (
                eat(2027, 3, 18, 9, 30),
                eat(2027, 3, 18, 10),
                "Opening remarks",
                "Main hall",
                "College Principal (TBC)",
            ),
            (
                eat(2027, 3, 18, 10),
                eat(2027, 3, 18, 13),
                "Project showcase and exhibitors",
                "Labs and foyer",
                "",
            ),
            (
                eat(2027, 3, 18, 14),
                eat(2027, 3, 18, 16, 30),
                "Pitching sessions",
                "Main hall",
                "Industry panel",
            ),
            (eat(2027, 3, 18, 16, 30), eat(2027, 3, 18, 17), "Closing and networking", "Foyer", ""),
        ],
    )

    dinner = _event(
        "finalists-dinner-2027",
        series=series,
        order_in_series=2,
        title="Finalists' Dinner and Industry Connect 2027",
        type=Event.Type.AWARDS,
        # Open to anyone: Single, Couple and Alumni tickets (Dinner poster, Dec 2026).
        audience=Event.Audience.ALL,
        # Red carpet from 3 PM (Dinner poster).
        starts_at=eat(2027, 3, 20, 15),
        ends_at=eat(2027, 3, 20, 23),
        venue="Arirang Hotel, Kampala",
        map_url="https://maps.google.com/?q=Arirang+Hotel+Kampala",
        summary="Awards night for the Class of 2027, with guests from industry.",
        body=(
            "An evening to celebrate the Class of 2027: awards, the best projects from the "
            "Career Fair, and time to connect with industry guests."
        ),
        owner=organiser,
        co_organisers=[treasurer],
        is_paid=True,
        contribution_target_ugx=28_000_000,
        # Dinner budget 44,100,000 is a placeholder (45,100,000 under review, spec §12).
        budget_ugx=44_100_000,
        sponsorship_target_ugx=16_100_000,
        **published,
    )
    _programme(
        dinner,
        [
            (eat(2027, 3, 20, 15), None, "Red carpet and photos", "Entrance", ""),
            (eat(2027, 3, 20, 18, 30), None, "Cocktails", "Terrace", ""),
            (eat(2027, 3, 20, 19, 30), None, "Dinner", "Ballroom", ""),
            (eat(2027, 3, 20, 20, 30), None, "Awards", "Ballroom", ""),
            (eat(2027, 3, 20, 22), None, "Industry Connect and dancing", "Ballroom", ""),
        ],
    )

    _event(
        "ai-careers-tech-talk",
        title="Tech Talk: Careers in AI (sample)",
        type=Event.Type.TECH,
        audience=Event.Audience.ALL,
        starts_at=eat(2027, 2, 11, 16),
        ends_at=eat(2027, 2, 11, 18),
        venue="Block B, Room 1 (sample)",
        summary="A fictional sample talk about getting started in AI and data careers.",
        owner=organiser2,
        **published,
    )
    _event(
        "freshers-social-2026",
        title="Freshers' Social 2026 (sample)",
        type=Event.Type.SOCIAL,
        audience=Event.Audience.ALL,
        starts_at=eat(2026, 10, 9, 17),
        ends_at=eat(2026, 10, 9, 21),
        venue="CoCIS Courtyard (sample)",
        summary="A fictional past event, to show how past events look.",
        owner=organiser2,
        **published,
    )
    _event(
        "hackathon-2027-draft",
        title="CoCIS Hackathon 2027 (sample draft)",
        type=Event.Type.TECH,
        audience=Event.Audience.ALL,
        starts_at=eat(2027, 4, 24, 8),
        ends_at=eat(2027, 4, 25, 18),
        venue="CoCIS Labs (sample)",
        summary="A fictional event waiting for approval.",
        owner=organiser2,
        status=Event.Status.PENDING,
    )

    series.fair_event = fair
    series.dinner_event = dinner
    series.save()

    site = SiteSettings.load()
    site.featured_series = series
    site.save()
    if stdout:
        stdout.write(f"  series {series.name}: {fair.title}, {dinner.title} + 3 samples")
