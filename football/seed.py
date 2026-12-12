"""Seed: CoCIS Football Tournament with one team per programme and year of study (13 teams:
BSSE years 1-4, BIST 1-3, CS 1-3, BLIS 1-3) in 4 groups (4/3/3/3), mixed so no group has two
teams from one programme. The top two of each group reach the quarter-finals, then semis,
third place and final. Some group results are in. Dates are relative to the day you seed."""

from __future__ import annotations

import random
from datetime import datetime, time, timedelta

from django.utils import timezone

from accounts.models import User
from events.models import Event, EventSeries

from .models import Match, MatchEvent, Player, Team, Tournament
from .services import set_status

# Programme code -> (full name, team colours). Courses offered at CoCIS.
PROGRAMMES = {
    "BSSE": ("Bachelor of Science in Software Engineering", "Green and white"),
    "BIST": ("Bachelor of Information Systems and Technology", "Blue and white"),
    "CS": ("Bachelor of Science in Computer Science", "Black and gold"),
    "BLIS": ("Bachelor of Library and Information Science", "Maroon"),
}
# Groups of (programme, year of study).
GROUPS = {
    "A": [("BSSE", 4), ("BIST", 1), ("CS", 2), ("BLIS", 3)],
    "B": [("BSSE", 1), ("BIST", 2), ("CS", 3)],
    "C": [("BSSE", 2), ("BIST", 3), ("BLIS", 1)],
    "D": [("BSSE", 3), ("CS", 1), ("BLIS", 2)],
}
FIRST = ["Allan", "Brian", "Calvin", "Derrick", "Edgar", "Fred", "Gideon", "Henry", "Isaac", "Joel"]
LAST = [
    "Okello",
    "Mugisha",
    "Ssempala",
    "Opio",
    "Tumusiime",
    "Waiswa",
    "Kato",
    "Odongo",
    "Byaruhanga",
    "Lubega",
]
# Round-robin pairings by group size (team indexes). In a group of three one team rests
# each round.
ROUNDS = {
    4: [[(0, 1), (2, 3)], [(0, 2), (1, 3)], [(0, 3), (1, 2)]],
    3: [[(0, 1)], [(1, 2)], [(2, 0)]],
}
PLAYED_ROUNDS = 2  # rounds 1-2 have results; round 3 is still to come
SCORES = [(2, 1), (0, 0), (1, 3), (2, 2), (3, 0), (1, 1)]
# Quarter-finals: group winners meet runners-up of another group.
QUARTERS = [("A1", "B2"), ("C1", "D2"), ("B1", "A2"), ("D1", "C2")]


def team_name(code: str, year: int) -> str:
    return f"{code} Year {year}"


def _eat(day, hh: int, mm: int = 0) -> datetime:
    return timezone.make_aware(datetime.combine(day, time(hh, mm)))


def seed_football(stdout=None) -> None:
    today = timezone.localdate()
    start, end = today - timedelta(days=10), today + timedelta(days=12)
    year = start.year  # the year the sample tournament is played
    series, _ = EventSeries.objects.update_or_create(
        slug=f"football-{year}",
        defaults={
            "name": f"CoCIS Football Tournament {year}",
            "year": year,
            "kind": EventSeries.Kind.FOOTBALL,
            "description": "One team per programme and year: 13 teams, four groups, one trophy. Player names are fictional sample data.",
        },
    )
    organiser = User.objects.filter(email="organiser@example.com").first()
    captain = User.objects.filter(email="student@example.com").first()
    tournament, created = Tournament.objects.update_or_create(
        year=year,
        defaults={
            "series": series,
            "starts_on": start,
            "ends_on": end,
            "is_published": True,
            "venues": "Freedom Square pitch\nCoCIS Annex pitch",
            "rules": "Seven-a-side, two halves of 20 minutes. Rolling substitutions.\n"
            "Win 3 points, draw 1. Top two in each group reach the quarter-finals.\n"
            "Drawn knockout matches go straight to penalties.",
            "registration_deadline": _eat(start, 17),
            "groups": ",".join(GROUPS),
            "squad_min": 7,
            "squad_max": 12,
        },
    )
    if organiser:
        tournament.organisers.add(organiser)
    if not created and tournament.matches.exists():
        if stdout:
            stdout.write("  Football tournament already seeded")
        return
    Event.objects.update_or_create(
        slug=f"football-tournament-{year}",
        defaults={
            "title": f"CoCIS Football Tournament {year}",
            "series": series,
            "type": Event.Type.SPORTS,
            "starts_at": _eat(start, 15),
            "ends_at": _eat(end, 18),
            "venue": "Freedom Square pitch",
            "summary": "Thirteen programme-and-year teams: group games, then quarter-finals, semi-finals and the final.",
            "status": Event.Status.PUBLISHED,
            "published_at": timezone.now(),
            "owner": organiser,
        },
    )
    rng = random.Random(2027)
    teams: dict[str, list[Team]] = {}
    number = 0
    for group, entries in GROUPS.items():
        teams[group] = []
        for code, year_of_study in entries:
            programme, colours = PROGRAMMES[code]
            team = Team.objects.create(
                tournament=tournament,
                name=team_name(code, year_of_study),
                programme=f"{programme}, year {year_of_study}",
                colours=colours,
                group=group,
                status=Team.Status.APPROVED,
                captain=captain if number == 0 else None,
            )
            Player.objects.bulk_create(
                Player(
                    team=team,
                    name=f"{rng.choice(FIRST)} {rng.choice(LAST)}",
                    reg_number=f"{26 - year_of_study}/U/{number * 100 + n:05d}",
                    shirt_number=n + 1,
                )
                for n in range(8)
            )
            teams[group].append(team)
            number += 1

    scores = iter(SCORES * 4)
    pitches = ["Freedom Square pitch", "CoCIS Annex pitch"]
    day = start
    for r in range(3):
        slot = 0
        for group, group_teams in teams.items():
            for h, a in ROUNDS[len(group_teams)][r]:
                match = Match.objects.create(
                    tournament=tournament,
                    stage=Match.Stage.GROUP,
                    group=group,
                    home=group_teams[h],
                    away=group_teams[a],
                    kickoff_at=_eat(day + timedelta(days=slot // 4), 14 + (slot % 2) * 2),
                    pitch=pitches[(slot // 2) % 2],
                )
                slot += 1
                if r < PLAYED_ROUNDS:
                    _play(match, *next(scores), rng)
        day += timedelta(days=4 if r == 0 else 9)

    final_day = end
    pitch = "Freedom Square pitch"
    final = Match.objects.create(
        tournament=tournament,
        stage=Match.Stage.FINAL,
        label="Final",
        kickoff_at=_eat(final_day, 17),
        pitch=pitch,
    )
    third = Match.objects.create(
        tournament=tournament,
        stage=Match.Stage.THIRD,
        label="Third place",
        kickoff_at=_eat(final_day, 15),
        pitch=pitch,
    )
    semis = [
        Match.objects.create(
            tournament=tournament,
            stage=Match.Stage.SF,
            label=f"Semi-final {n}",
            kickoff_at=_eat(final_day - timedelta(days=2), 15 + (n - 1) * 2),
            pitch=pitch,
            next_match=final,
            next_slot="home" if n == 1 else "away",
            loser_next_match=third,
            loser_next_slot="home" if n == 1 else "away",
        )
        for n in (1, 2)
    ]
    for n, (home, away) in enumerate(QUARTERS, start=1):
        Match.objects.create(
            tournament=tournament,
            stage=Match.Stage.QF,
            label=f"Quarter-final {n}",
            home_source=home,
            away_source=away,
            kickoff_at=_eat(final_day - timedelta(days=4 + (n - 1) // 2), 14 + ((n - 1) % 2) * 2),
            pitch=pitch,
            next_match=semis[(n - 1) // 2],
            next_slot="home" if n % 2 else "away",
        )
    if stdout:
        group_games = sum(len(ROUNDS[len(t)][0]) * 3 for t in teams.values())
        stdout.write(
            f"  Football: {number} teams in {len(teams)} groups, {group_games} group fixtures, "
            "quarter-finals, semi-finals, third place and final"
        )


def _play(match: Match, home_goals: int, away_goals: int, rng: random.Random) -> None:
    for team, goals in ((match.home, home_goals), (match.away, away_goals)):
        players = list(team.players.all())
        for _ in range(goals):
            MatchEvent.objects.create(
                match=match,
                type=MatchEvent.Type.GOAL,
                team=team,
                player=rng.choice(players),
                minute=rng.randint(2, 40),
            )
    if rng.random() < 0.6:
        offender = rng.choice(list(match.home.players.all()))
        MatchEvent.objects.create(
            match=match,
            type=MatchEvent.Type.YELLOW,
            team=match.home,
            player=offender,
            minute=rng.randint(5, 40),
        )
    match.home_score, match.away_score = home_goals, away_goals
    match.status = Match.Status.LIVE
    match.save()
    set_status(match, Match.Status.FULL_TIME, actor=None)
