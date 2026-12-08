"""CW-01 progress bars. Targets come from the series' events (data, not code).

Raised amounts are filled in by later milestones:
- sponsorship: paid sponsorships; pledges shown separately (PLAN.md Q1)
- contributions: paid contribution tickets + offline payments
"""

from __future__ import annotations

from dataclasses import dataclass

from django.db.models import Sum

from events.models import EventSeries


@dataclass(frozen=True)
class Progress:
    label: str
    raised: int
    target: int
    pledged: int = 0

    @property
    def percent(self) -> int:
        return int(self.raised * 100 / self.target) if self.target else 0

    @property
    def bar_percent(self) -> int:
        return min(self.percent, 100)

    @property
    def pledged_bar_percent(self) -> int:
        if not self.target:
            return 0
        return max(
            0, min(int((self.raised + self.pledged) * 100 / self.target), 100) - self.bar_percent
        )


def _target(series: EventSeries, field: str) -> int:
    return series.public_events().aggregate(total=Sum(field))["total"] or 0


def sponsorship_raised(series: EventSeries) -> tuple[int, int]:
    """(paid, pledged) from recorded sponsorships; in-kind at declared value (PLAN.md Q1)."""
    from sponsors.models import Sponsorship

    return Sponsorship.objects.filter(series=series).totals()


def contributions_collected(series: EventSeries) -> int:
    """Paid contribution tickets + offline contributions, over the series' events (FR-08)."""
    from tickets.contributions import collected

    return sum(
        collected(e) for e in series.public_events().filter(contribution_target_ugx__isnull=False)
    )


def sponsorship_progress(series: EventSeries) -> Progress:
    paid, pledged = sponsorship_raised(series)
    return Progress("Sponsorship raised", paid, _target(series, "sponsorship_target_ugx"), pledged)


def contribution_progress(series: EventSeries) -> Progress:
    return Progress(
        "Student contributions",
        contributions_collected(series),
        _target(series, "contribution_target_ugx"),
    )
