"""FT-06 league table. 3 points for a win, 1 for a draw, 0 for a loss. Only full-time results
count (live, half-time, scheduled and postponed matches never do).

Order: points, goal difference, goals for, then head-to-head (PLAN.md Q9): a mini-table of
the matches among only the still-level teams (points, GD, GF). Teams still level after that
are listed by name and flagged `decided_by_organisers`.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from itertools import groupby

from .models import Match, Team, Tournament

WIN, DRAW = 3, 1


@dataclass
class Row:
    team: Team
    played: int = 0
    won: int = 0
    drawn: int = 0
    lost: int = 0
    goals_for: int = 0
    goals_against: int = 0
    decided_by_organisers: bool = False

    @property
    def goal_difference(self) -> int:
        return self.goals_for - self.goals_against

    @property
    def points(self) -> int:
        return self.won * WIN + self.drawn * DRAW

    def key(self) -> tuple[int, int, int]:
        return (self.points, self.goal_difference, self.goals_for)


def _apply(rows: dict[int, Row], match: Match) -> None:
    home, away = rows.get(match.home_id), rows.get(match.away_id)
    if home is None or away is None:
        return
    for row, scored, conceded in (
        (home, match.home_score, match.away_score),
        (away, match.away_score, match.home_score),
    ):
        row.played += 1
        row.goals_for += scored
        row.goals_against += conceded
        if scored > conceded:
            row.won += 1
        elif scored == conceded:
            row.drawn += 1
        else:
            row.lost += 1


def build_table(teams: Iterable[Team], matches: Iterable[Match]) -> list[Row]:
    teams = list(teams)
    matches = [m for m in matches if m.status == Match.Status.FULL_TIME]
    rows = {t.pk: Row(t) for t in teams}
    for m in matches:
        _apply(rows, m)
    ordered = sorted(
        rows.values(), key=lambda r: (-r.points, -r.goal_difference, -r.goals_for, r.team.name)
    )
    result: list[Row] = []
    for _, tied in groupby(ordered, key=Row.key):
        tied = list(tied)
        result.extend(_head_to_head(tied, matches) if len(tied) > 1 else tied)
    return result


def _head_to_head(tied: list[Row], matches: list[Match]) -> list[Row]:
    ids = {r.team.pk for r in tied}
    mini = {r.team.pk: Row(r.team) for r in tied}
    for m in matches:
        if m.home_id in ids and m.away_id in ids:
            _apply(mini, m)
    by_mini = sorted(tied, key=lambda r: (*(-v for v in mini[r.team.pk].key()), r.team.name))
    for _, still in groupby(by_mini, key=lambda r: mini[r.team.pk].key()):
        still = list(still)
        if len(still) > 1:
            for r in still:
                r.decided_by_organisers = True
    return by_mini


def group_matches(tournament: Tournament, group: str = ""):
    qs = tournament.matches.filter(stage=Match.Stage.GROUP).select_related("home", "away")
    return qs.filter(group=group) if group else qs


def group_teams(tournament: Tournament, group: str = ""):
    qs = tournament.teams.filter(status=Team.Status.APPROVED)
    return qs.filter(group=group) if group else qs


def tables(tournament: Tournament) -> list[tuple[str, list[Row]]]:
    """[(group name or '', rows)] for every group, or one league table."""
    if not tournament.has_groups:
        return [("", build_table(group_teams(tournament), group_matches(tournament)))]
    return [
        (g, build_table(group_teams(tournament, g), group_matches(tournament, g)))
        for g in tournament.group_list
    ]
