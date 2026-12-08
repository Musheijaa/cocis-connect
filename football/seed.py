"""Seed: CoCIS Football Tournament with 8 fictional teams in 2 groups, the group fixtures
(some with full-time results), and a knockout bracket from the semi-finals (spec §10).
Dates are relative to the day you seed, so the demo always has results and upcoming games."""

from __future__ import annotations

import random
from datetime import datetime, time, timedelta

from django.utils import timezone

from accounts.models import User
from events.models import Event, EventSeries

from .models import Match, MatchEvent, Player, Team, Tournament
from .services import set_status

TEAMS = {
    "A": [
        ("Byte Strikers", "BSc Computer Science", "Green and white"),
        ("Null Pointers FC", "BSc Software Engineering", "Black"),
        ("Kernel Kings", "Bachelor of Information Technology", "Red and black"),
        ("Recursive Rangers", "Bachelor of Information Systems and Technology", "Blue"),
    ],
    "B": [
        ("Binary Bees", "BSc Computer Science", "Yellow and black"),
        ("Firewall FC", "Bachelor of Library and Information Science", "Orange"),
        ("Pixel Panthers", "BSc Software Engineering", "Purple"),
        ("Cache Rovers", "Bachelor of Records and Archives Management", "White"),
    ],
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
# Round-robin pairings for four teams (indexes): three rounds.
ROUNDS = [[(0, 1), (2, 3)], [(0, 2), (1, 3)], [(0, 3), (1, 2)]]
RESULTS = {0: [(2, 1), (0, 0)], 1: [(1, 3), (2, 2)]}  # rounds 1-2 played; round 3 to come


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
            "description": "Eight programme teams, two groups, one trophy. Fictional sample data.",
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
            "Win 3 points, draw 1. Top two in each group reach the semi-finals.\n"
            "Drawn knockout matches go straight to penalties.",
            "registration_deadline": _eat(start, 17),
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
            "summary": "Group games, then semi-finals and the final.",
            "status": Event.Status.PUBLISHED,
            "published_at": timezone.now(),
            "owner": organiser,
        },
    )
    rng = random.Random(2027)
    teams: dict[str, list[Team]] = {}
    for group, entries in TEAMS.items():
        teams[group] = []
        for i, (name, programme, colours) in enumerate(entries):
            team = Team.objects.create(
                tournament=tournament,
                name=name,
                programme=programme,
                colours=colours,
                group=group,
                status=Team.Status.APPROVED,
                captain=captain if (group, i) == ("A", 0) else None,
            )
            Player.objects.bulk_create(
                Player(
                    team=team,
                    name=f"{rng.choice(FIRST)} {rng.choice(LAST)}",
                    reg_number=f"24/U/{ord(group) * 100 + i * 10 + n:05d}",
                    shirt_number=n + 1,
                )
                for n in range(8)
            )
            teams[group].append(team)

    day = start
    for r, pairs in enumerate(ROUNDS):
        for gi, group in enumerate(TEAMS):
            for pi, (h, a) in enumerate(pairs):
                match = Match.objects.create(
                    tournament=tournament,
                    stage=Match.Stage.GROUP,
                    group=group,
                    home=teams[group][h],
                    away=teams[group][a],
                    kickoff_at=_eat(day + timedelta(days=gi), 16 + pi * 1),
                    pitch="Freedom Square pitch",
                )
                if r in RESULTS:
                    _play(match, *RESULTS[r][pi], rng)
        day += timedelta(days=4 if r == 0 else 9)
    final_day = end
    final = Match.objects.create(
        tournament=tournament,
        stage=Match.Stage.FINAL,
        label="Final",
        kickoff_at=_eat(final_day, 17),
        pitch="Freedom Square pitch",
    )
    third = Match.objects.create(
        tournament=tournament,
        stage=Match.Stage.THIRD,
        label="Third place",
        kickoff_at=_eat(final_day, 15),
        pitch="Freedom Square pitch",
    )
    for n, (home, away) in enumerate((("A1", "B2"), ("B1", "A2")), start=1):
        Match.objects.create(
            tournament=tournament,
            stage=Match.Stage.SF,
            label=f"Semi-final {n}",
            home_source=home,
            away_source=away,
            kickoff_at=_eat(final_day - timedelta(days=3), 15 + (n - 1) * 2),
            pitch="Freedom Square pitch",
            next_match=final,
            next_slot="home" if n == 1 else "away",
            loser_next_match=third,
            loser_next_slot="home" if n == 1 else "away",
        )
    if stdout:
        stdout.write(
            "  Football: 8 teams, 12 group fixtures (8 played), semi-finals, third place and final"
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
