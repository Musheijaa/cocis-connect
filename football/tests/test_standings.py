"""FT-06: 3/1/0; points, GD, GF, head-to-head; only full-time results count."""

from __future__ import annotations

import pytest

from football.models import Match
from football.standings import build_table, group_matches, group_teams, tables

from .conftest import make_team, play

pytestmark = pytest.mark.django_db


def table(t):
    rows = build_table(group_teams(t, "A"), group_matches(t, "A"))
    return [
        (
            r.team.name,
            r.played,
            r.won,
            r.drawn,
            r.lost,
            r.goals_for,
            r.goals_against,
            r.goal_difference,
            r.points,
        )
        for r in rows
    ]


def names(t):
    return [r[0] for r in table(t)]


def test_points_three_one_zero_and_columns(tournament):
    a, b, c = (make_team(tournament, n) for n in ("Alpha", "Bravo", "Charlie"))
    play(tournament, a, b, 2, 0)
    play(tournament, b, c, 1, 1)
    assert table(tournament) == [
        ("Alpha", 1, 1, 0, 0, 2, 0, 2, 3),
        ("Charlie", 1, 0, 1, 0, 1, 1, 0, 1),
        ("Bravo", 2, 0, 1, 1, 1, 3, -2, 1),
    ]


def test_live_scheduled_and_postponed_matches_never_count(tournament):
    a, b = make_team(tournament, "Alpha"), make_team(tournament, "Bravo")
    play(tournament, a, b, 5, 0, status=Match.Status.LIVE)
    play(tournament, a, b, 5, 0, status=Match.Status.HALF_TIME)
    play(tournament, a, b, 5, 0, status=Match.Status.POSTPONED)
    play(tournament, a, b, 5, 0, status=Match.Status.SCHEDULED)
    assert all(row[1] == 0 for row in table(tournament))


def test_goal_difference_breaks_equal_points(tournament):
    a, b, c, d = (make_team(tournament, n) for n in ("Alpha", "Bravo", "Charlie", "Delta"))
    play(tournament, a, c, 1, 0)  # Alpha +1
    play(tournament, b, d, 3, 0)  # Bravo +3
    assert names(tournament)[:2] == ["Bravo", "Alpha"]


def test_goals_for_breaks_equal_goal_difference(tournament):
    a, b, c, d = (make_team(tournament, n) for n in ("Alpha", "Bravo", "Charlie", "Delta"))
    play(tournament, a, c, 1, 0)  # +1, GF 1
    play(tournament, b, d, 3, 2)  # +1, GF 3
    assert names(tournament)[:2] == ["Bravo", "Alpha"]


def test_head_to_head_breaks_equal_points_gd_and_gf(tournament):
    a, b, c, d = (make_team(tournament, n) for n in ("Alpha", "Bravo", "Charlie", "Delta"))
    # Alpha and Bravo: 3 pts, GD 0, GF 2 each; Bravo beat Alpha.
    play(tournament, b, a, 1, 0)
    play(tournament, a, c, 2, 1)
    play(tournament, b, d, 1, 2)
    rows = {r[0]: r for r in table(tournament)}
    assert rows["Alpha"][5:] == rows["Bravo"][5:] == (2, 2, 0, 3)  # GF, GA, GD, Pts all level
    assert names(tournament).index("Bravo") < names(tournament).index("Alpha")


def test_three_way_tie_uses_mini_table_then_name_with_note(tournament):
    a, b, c = (make_team(tournament, n) for n in ("Charlie", "Alpha", "Bravo"))
    # A perfect circle: each wins 1-0 once. Level on everything, including head-to-head.
    play(tournament, a, b, 1, 0)
    play(tournament, b, c, 1, 0)
    play(tournament, c, a, 1, 0)
    rows = build_table(group_teams(tournament, "A"), group_matches(tournament, "A"))
    assert [r.team.name for r in rows] == ["Alpha", "Bravo", "Charlie"]
    assert all(r.decided_by_organisers for r in rows)


def test_three_way_tie_split_by_mini_table(tournament):
    a, b, c, d = (make_team(tournament, n) for n in ("Alpha", "Bravo", "Charlie", "Delta"))
    # Overall all three have 6 pts, GD +3, GF 6. Among themselves (each won once):
    # Charlie GD +2, Bravo 0, Alpha -2.
    play(tournament, c, a, 3, 0)
    play(tournament, a, b, 1, 0)
    play(tournament, b, c, 1, 0)
    play(tournament, a, d, 5, 0)
    play(tournament, b, d, 5, 2)
    play(tournament, c, d, 3, 2)
    rows = build_table(group_teams(tournament, "A"), group_matches(tournament, "A"))
    top = rows[:3]
    assert len({r.key() for r in top}) == 1  # level overall
    assert [r.team.name for r in top] == ["Charlie", "Bravo", "Alpha"]
    assert not any(r.decided_by_organisers for r in top)


def test_league_format_has_one_table(tournament):
    tournament.format = tournament.Format.LEAGUE
    tournament.save()
    a, b = make_team(tournament, "Alpha", group=""), make_team(tournament, "Bravo", group="")
    play(tournament, a, b, 1, 0, group="")
    [(group, rows)] = tables(tournament)
    assert group == "" and rows[0].team == a
