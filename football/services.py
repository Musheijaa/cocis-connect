"""Results, match events and bracket progression (FT-04, FT-05, FT-07)."""

from __future__ import annotations

from typing import Any

from django.db import transaction
from django.db.models import Count, F, Q

from core.audit import audit
from core.emails import queue_email

from .models import Match, MatchEvent, Player, Team, Tournament
from .standings import build_table, group_matches, group_teams


class FootballError(Exception):
    pass


def _lock(match: Match) -> Match:
    return (
        Match.objects.select_for_update(of=("self",))
        .select_related("home", "away", "tournament")
        .get(pk=match.pk)
    )


@transaction.atomic
def record_event(match: Match, *, type: str, player: Player, minute: int, actor: Any) -> MatchEvent:
    """Add a goal, own goal or card. Goals update the score."""
    match = _lock(match)
    if player.team_id not in (match.home_id, match.away_id):
        raise FootballError(f"{player.name} doesn't play for either team.")
    if match.status in (Match.Status.SCHEDULED, Match.Status.POSTPONED):
        raise FootballError("Start the match before recording events.")
    event = MatchEvent.objects.create(
        match=match, type=type, player=player, team_id=player.team_id, minute=minute
    )
    _adjust_score(match, event, +1)
    return event


@transaction.atomic
def delete_event(event: MatchEvent, actor: Any) -> None:
    match = _lock(event.match)
    _adjust_score(match, event, -1)
    event.delete()


def _adjust_score(match: Match, event: MatchEvent, delta: int) -> None:
    event.match = match
    scorer = event.scoring_team_id
    if scorer is None:
        return
    field = "home_score" if scorer == match.home_id else "away_score"
    setattr(match, field, max(getattr(match, field) + delta, 0))
    match.save(update_fields=[field, "updated_at"])
    if match.status == Match.Status.FULL_TIME:
        _after_result(match, actor=None, reason="goal changed after full-time")


@transaction.atomic
def set_score(
    match: Match, *, home: int, away: int, home_pens: int | None, away_pens: int | None, actor: Any
) -> Match:
    match = _lock(match)
    if (home_pens is None) != (away_pens is None):
        raise FootballError("Enter both penalty scores, or neither.")
    if home_pens is not None and (not match.is_knockout or home != away):
        raise FootballError("Penalties only decide drawn knockout matches.")
    old = {"score": match.score_text}
    match.home_score, match.away_score, match.home_pens, match.away_pens = (
        home,
        away,
        home_pens,
        away_pens,
    )
    match.save(update_fields=["home_score", "away_score", "home_pens", "away_pens", "updated_at"])
    if match.status == Match.Status.FULL_TIME:
        audit(
            actor,
            "football.result_edited",
            match,
            changes={"score": [old["score"], match.score_text]},
        )
        _after_result(match, actor=actor, reason="score edited")
    return match


@transaction.atomic
def set_status(match: Match, status: str, actor: Any) -> Match:
    match = _lock(match)
    if status not in Match.Status.values:
        raise FootballError("Unknown status.")
    if (
        status != Match.Status.SCHEDULED
        and status != Match.Status.POSTPONED
        and not (match.home and match.away)
    ):
        raise FootballError("Both teams must be known before kick-off.")
    old = match.status
    match.status = status
    if status == Match.Status.FULL_TIME and match.is_knockout and match.winner() is None:
        raise FootballError("A knockout match needs a winner: enter the penalty shoot-out score.")
    match.save(update_fields=["status", "updated_at"])
    if status == Match.Status.FULL_TIME:
        audit(
            actor,
            "football.full_time",
            match,
            changes={"status": [old, status], "score": match.score_text},
        )
        _after_result(match, actor=actor, reason="full-time")
    elif old == Match.Status.FULL_TIME:
        audit(actor, "football.result_reopened", match, changes={"status": [old, status]})
        _clear_progression(match)
    return match


def _after_result(match: Match, *, actor: Any, reason: str) -> None:
    """Move the winner (and the loser, for the third-place play-off) into the next match."""
    if not match.is_knockout:
        return
    winner, loser = match.winner(), match.loser()
    if winner is None:
        _clear_progression(match)
        return
    for target, slot, team in (
        (match.next_match_id, match.next_slot, winner),
        (match.loser_next_match_id, match.loser_next_slot, loser),
    ):
        if target and slot:
            _place(target, slot, team)


def _place(match_id: int, slot: str, team: Team | None) -> None:
    target = Match.objects.select_for_update().get(pk=match_id)
    if target.status not in (Match.Status.SCHEDULED, Match.Status.POSTPONED):
        raise FootballError(f"{target.stage_label} has already started; change its teams by hand.")
    setattr(target, slot, team)
    target.save(update_fields=[slot, "updated_at"])


def _clear_progression(match: Match) -> None:
    for target, slot in (
        (match.next_match_id, match.next_slot),
        (match.loser_next_match_id, match.loser_next_slot),
    ):
        if target and slot:
            _place(target, slot, None)


@transaction.atomic
def fill_knockouts_from_groups(tournament: Tournament, actor: Any) -> int:
    """Put group winners and runners-up into knockout slots such as "A1" or "B2".
    Each group must have finished all its matches."""
    filled = 0
    tables = {}
    for group in tournament.group_list:
        matches = list(group_matches(tournament, group))
        if not matches or any(m.status != Match.Status.FULL_TIME for m in matches):
            continue
        tables[group] = build_table(group_teams(tournament, group), matches)
    for match in tournament.matches.select_for_update().exclude(stage=Match.Stage.GROUP):
        changed = []
        for side, source in (("home", match.home_source), ("away", match.away_source)):
            if not source or not source[-1].isdigit():
                continue
            group, place = source[:-1], int(source[-1])
            rows = tables.get(group)
            if rows and len(rows) >= place:
                setattr(match, side, rows[place - 1].team)
                changed.append(side)
        if changed and match.status == Match.Status.SCHEDULED:
            match.save(update_fields=[*changed, "updated_at"])
            filled += len(changed)
    if filled:
        audit(actor, "football.knockouts_filled", tournament, changes={"slots": filled})
    return filled


# --- Statistics (FT-08, FT-09) ----------------------------------------------------------------


def top_scorers(tournament: Tournament, limit: int = 10):
    return (
        Player.objects.filter(match_events__match__tournament=tournament)
        .annotate(
            goals=Count(
                "match_events",
                filter=Q(match_events__type=MatchEvent.Type.GOAL)
                & Q(
                    match_events__match__status__in=[
                        Match.Status.LIVE,
                        Match.Status.HALF_TIME,
                        Match.Status.FULL_TIME,
                    ]
                ),
            )
        )
        .filter(goals__gt=0)
        .select_related("team")
        .order_by("-goals", "name")[:limit]
    )


def discipline(tournament: Tournament):
    counted = Q(
        match_events__match__status__in=[
            Match.Status.LIVE,
            Match.Status.HALF_TIME,
            Match.Status.FULL_TIME,
        ]
    )
    return (
        Player.objects.filter(match_events__match__tournament=tournament)
        .annotate(
            yellows=Count(
                "match_events", filter=Q(match_events__type=MatchEvent.Type.YELLOW) & counted
            ),
            reds=Count("match_events", filter=Q(match_events__type=MatchEvent.Type.RED) & counted),
        )
        .filter(Q(yellows__gt=0) | Q(reds__gt=0))
        .select_related("team")
        .order_by(F("reds").desc(), F("yellows").desc(), "name")
    )


def final_match(tournament: Tournament) -> Match | None:
    return tournament.matches.filter(stage=Match.Stage.FINAL).select_related("home", "away").first()


def champion(tournament: Tournament) -> Team | None:
    final = final_match(tournament)
    return final.winner() if final else None


def up_next_match(tournament: Tournament, now) -> Match | None:
    live = (
        tournament.matches.filter(status__in=[Match.Status.LIVE, Match.Status.HALF_TIME])
        .select_related("home", "away")
        .first()
    )
    if live:
        return live
    return (
        tournament.matches.filter(status=Match.Status.SCHEDULED, kickoff_at__gte=now)
        .select_related("home", "away")
        .order_by("kickoff_at")
        .first()
    )


# --- Team registration (FT-02) ----------------------------------------------------------------


def notify_team_registered(team: Team) -> None:
    emails = [u.email for u in team.tournament.organisers.all()]
    if emails:
        queue_email(
            emails,
            f"New team registered: {team.name}",
            "football/emails/team_registered",
            {"team": team},
        )


@transaction.atomic
def review_team(team: Team, *, approve: bool, note: str, group: str, actor: Any) -> Team:
    team = Team.objects.select_for_update().get(pk=team.pk)
    old = team.status
    team.status = Team.Status.APPROVED if approve else Team.Status.REJECTED
    team.review_note = note[:255]
    if approve and group:
        team.group = group
    team.save(update_fields=["status", "review_note", "group", "updated_at"])
    audit(
        actor, "football.team_reviewed", team, changes={"status": [old, team.status], "note": note}
    )
    if team.captain and team.captain.email:
        queue_email(
            team.captain.email,
            f"{team.name}: {team.get_status_display().lower()}",
            "football/emails/team_reviewed",
            {"team": team},
        )
    return team
