from __future__ import annotations

from datetime import date, timedelta

import pytest
from django.utils import timezone

from events.models import EventSeries
from football.models import Match, Player, Team, Tournament


@pytest.fixture
def tournament(db, organiser):
    series = EventSeries.objects.create(
        name="CoCIS Football 2027", slug="football-2027", year=2027, kind=EventSeries.Kind.FOOTBALL
    )
    t = Tournament.objects.create(
        series=series,
        year=2027,
        starts_on=date(2027, 1, 10),
        ends_on=date(2027, 2, 10),
        is_published=True,
        registration_deadline=timezone.now() + timedelta(days=5),
        squad_min=2,
        squad_max=4,
        venues="Main pitch",
    )
    t.organisers.add(organiser)
    return t


def make_team(t: Tournament, name: str, group: str = "A", players: int = 3, **kw) -> Team:
    team = Team.objects.create(
        tournament=t, name=name, group=group, status=Team.Status.APPROVED, **kw
    )
    for n in range(players):
        Player.objects.create(
            team=team,
            name=f"{name} P{n + 1}",
            reg_number=f"{name[:3].upper()}/{n}",
            shirt_number=n + 1,
        )
    return team


def play(
    t: Tournament,
    home: Team,
    away: Team,
    hs: int,
    as_: int,
    *,
    status=Match.Status.FULL_TIME,
    stage=Match.Stage.GROUP,
    group="A",
    **kw,
) -> Match:
    return Match.objects.create(
        tournament=t,
        stage=stage,
        group=group if stage == Match.Stage.GROUP else "",
        home=home,
        away=away,
        home_score=hs,
        away_score=as_,
        status=status,
        kickoff_at=timezone.now(),
        **kw,
    )
