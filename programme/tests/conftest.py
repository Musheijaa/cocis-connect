from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from core.models import SiteSettings
from events.models import Event, EventSeries
from events.tests.factories import make_event
from tickets.models import TicketType

EAT = ZoneInfo("Africa/Kampala")
FAIR_START = datetime(2027, 3, 18, 9, tzinfo=EAT)
FAIR_END = datetime(2027, 3, 18, 17, tzinfo=EAT)
DINNER_START = datetime(2027, 3, 20, 18, 30, tzinfo=EAT)
DINNER_END = datetime(2027, 3, 20, 23, tzinfo=EAT)
SALES_START = datetime(2026, 1, 1, tzinfo=EAT)


@pytest.fixture
def career_week(db, organiser):
    series = EventSeries.objects.create(
        name="CoCIS Career Week 2027",
        slug="career-week-2027",
        year=2027,
        kind=EventSeries.Kind.CAREER_WEEK,
        description="Fair then Dinner.",
    )
    fair = make_event(
        organiser,
        title="Career Fair",
        series=series,
        type=Event.Type.CAREER,
        starts_at=FAIR_START,
        duration=FAIR_END - FAIR_START,
        sponsorship_target_ugx=25_690_500,
        budget_ugx=25_690_500,
    )
    dinner = make_event(
        organiser,
        title="Finalists' Dinner",
        series=series,
        type=Event.Type.AWARDS,
        starts_at=DINNER_START,
        duration=DINNER_END - DINNER_START,
        is_paid=True,
        sponsorship_target_ugx=16_100_000,
        contribution_target_ugx=28_000_000,
    )
    series.fair_event, series.dinner_event = fair, dinner
    series.save()
    TicketType.objects.create(
        event=dinner,
        name="Finalist",
        price_ugx=0,
        sales_start=SALES_START,
        sales_end=DINNER_END,
        max_per_order=1,
        requires_reg_number=True,
        counts_toward_contribution=True,
    )
    TicketType.objects.create(
        event=dinner,
        name="Guest",
        price_ugx=0,
        quantity_total=100,
        sales_start=SALES_START,
        sales_end=DINNER_END,
        max_per_order=4,
    )
    settings_obj = SiteSettings.load()
    settings_obj.featured_series = series
    settings_obj.save()
    return series


__all__ = [
    "SALES_START",
    "EAT",
    "FAIR_START",
    "FAIR_END",
    "DINNER_START",
    "DINNER_END",
    "timedelta",
]
