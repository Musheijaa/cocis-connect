"""FT-04/05/07/08/10: live status, events, bracket progression with penalties, stats, sharing."""

from __future__ import annotations

import pytest
from django.urls import reverse
from django.utils import timezone

from core.models import AuditLog
from football import services
from football.models import Match, MatchEvent

from .conftest import make_team, play

pytestmark = pytest.mark.django_db


@pytest.fixture
def bracket(tournament):
    teams = [
        make_team(tournament, n, group="A" if i < 2 else "B")
        for i, n in enumerate(("Alpha", "Bravo", "Charlie", "Delta"))
    ]
    now = timezone.now()
    final = Match.objects.create(tournament=tournament, stage=Match.Stage.FINAL, kickoff_at=now)
    third = Match.objects.create(tournament=tournament, stage=Match.Stage.THIRD, kickoff_at=now)
    sf1 = Match.objects.create(
        tournament=tournament,
        stage=Match.Stage.SF,
        home=teams[0],
        away=teams[3],
        kickoff_at=now,
        next_match=final,
        next_slot="home",
        loser_next_match=third,
        loser_next_slot="home",
        status=Match.Status.LIVE,
    )
    sf2 = Match.objects.create(
        tournament=tournament,
        stage=Match.Stage.SF,
        home=teams[2],
        away=teams[1],
        kickoff_at=now,
        next_match=final,
        next_slot="away",
        loser_next_match=third,
        loser_next_slot="away",
        status=Match.Status.LIVE,
    )
    return teams, sf1, sf2, third, final


def test_winner_and_loser_progress(bracket, organiser):
    (alpha, bravo, charlie, delta), sf1, sf2, third, final = bracket
    services.set_score(sf1, home=2, away=1, home_pens=None, away_pens=None, actor=organiser)
    services.set_status(sf1, Match.Status.FULL_TIME, organiser)
    final.refresh_from_db()
    third.refresh_from_db()
    assert final.home == alpha and third.home == delta


def test_drawn_knockout_needs_penalties(bracket, organiser):
    _, sf1, sf2, third, final = bracket
    services.set_score(sf2, home=1, away=1, home_pens=None, away_pens=None, actor=organiser)
    with pytest.raises(services.FootballError, match="penalty"):
        services.set_status(sf2, Match.Status.FULL_TIME, organiser)
    with pytest.raises(services.FootballError, match="both"):
        services.set_score(sf2, home=1, away=1, home_pens=4, away_pens=None, actor=organiser)
    services.set_score(sf2, home=1, away=1, home_pens=3, away_pens=4, actor=organiser)
    services.set_status(sf2, Match.Status.FULL_TIME, organiser)
    final.refresh_from_db()
    third.refresh_from_db()
    assert final.away.name == "Bravo" and third.away.name == "Charlie"
    sf2.refresh_from_db()
    assert sf2.score_text == "1–1 (3–4 pens)"


def test_penalties_rejected_for_group_games_and_non_draws(tournament, organiser):
    a, b = make_team(tournament, "Alpha"), make_team(tournament, "Bravo")
    m = play(tournament, a, b, 1, 1, status=Match.Status.LIVE)
    with pytest.raises(services.FootballError, match="drawn knockout"):
        services.set_score(m, home=1, away=1, home_pens=4, away_pens=3, actor=organiser)


def test_reopening_a_result_clears_the_next_slot_and_edits_are_audited(bracket, organiser):
    (alpha, *_), sf1, _, third, final = bracket
    services.set_score(sf1, home=2, away=0, home_pens=None, away_pens=None, actor=organiser)
    services.set_status(sf1, Match.Status.FULL_TIME, organiser)
    services.set_score(sf1, home=0, away=2, home_pens=None, away_pens=None, actor=organiser)
    final.refresh_from_db()
    assert final.home.name == "Delta"
    assert AuditLog.objects.filter(action="football.result_edited").exists()
    services.set_status(sf1, Match.Status.LIVE, organiser)
    final.refresh_from_db()
    assert final.home is None


def test_goal_events_update_score_and_own_goals_count_for_the_other_side(tournament, organiser):
    a, b = make_team(tournament, "Alpha"), make_team(tournament, "Bravo")
    m = play(tournament, a, b, 0, 0, status=Match.Status.SCHEDULED)
    with pytest.raises(services.FootballError, match="Start the match"):
        services.record_event(m, type="goal", player=a.players.first(), minute=3, actor=organiser)
    services.set_status(m, Match.Status.LIVE, organiser)
    services.record_event(m, type="goal", player=a.players.first(), minute=3, actor=organiser)
    og = services.record_event(
        m, type="own_goal", player=a.players.last(), minute=9, actor=organiser
    )
    services.record_event(m, type="yellow", player=b.players.first(), minute=12, actor=organiser)
    m.refresh_from_db()
    assert (m.home_score, m.away_score) == (1, 1)
    services.delete_event(og, organiser)
    m.refresh_from_db()
    assert (m.home_score, m.away_score) == (1, 0)
    other = make_team(tournament, "Outsider")
    with pytest.raises(services.FootballError, match="doesn't play"):
        services.record_event(
            m, type="goal", player=other.players.first(), minute=5, actor=organiser
        )


def test_top_scorers_exclude_own_goals_and_discipline(tournament, organiser):
    a, b = make_team(tournament, "Alpha"), make_team(tournament, "Bravo")
    m = play(tournament, a, b, 0, 0, status=Match.Status.LIVE)
    striker = a.players.first()
    for minute in (1, 2):
        services.record_event(m, type="goal", player=striker, minute=minute, actor=organiser)
    services.record_event(m, type="own_goal", player=b.players.first(), minute=4, actor=organiser)
    services.record_event(m, type="red", player=b.players.first(), minute=5, actor=organiser)
    scorers = list(services.top_scorers(tournament))
    assert [(p.name, p.goals) for p in scorers] == [(striker.name, 2)]
    [card] = list(services.discipline(tournament))
    assert card.reds == 1 and card.yellows == 0


def test_fill_semis_from_group_tables(tournament, organiser):
    a1, a2 = make_team(tournament, "Alpha"), make_team(tournament, "Bravo")
    b1, b2 = make_team(tournament, "Charlie", group="B"), make_team(tournament, "Delta", group="B")
    play(tournament, a1, a2, 2, 0)
    pending = play(tournament, b1, b2, 0, 0, status=Match.Status.SCHEDULED, group="B")
    sf = Match.objects.create(
        tournament=tournament,
        stage=Match.Stage.SF,
        home_source="A1",
        away_source="B2",
        kickoff_at=timezone.now(),
    )
    assert sf.home_name == "Winner Group A" and sf.away_name == "Runner-up Group B"
    services.fill_knockouts_from_groups(tournament, organiser)
    sf.refresh_from_db()
    assert sf.home == a1 and sf.away is None  # group B not finished
    pending.home_score, pending.status = 1, Match.Status.FULL_TIME
    pending.save()
    services.fill_knockouts_from_groups(tournament, organiser)
    sf.refresh_from_db()
    assert sf.away == b2


def test_champion_and_share_text(bracket, organiser):
    (alpha, bravo, *_), sf1, sf2, third, final = bracket
    final.home, final.away, final.home_score, final.away_score, final.status = (
        alpha,
        bravo,
        2,
        1,
        Match.Status.FULL_TIME,
    )
    final.save()
    assert services.champion(final.tournament) == alpha
    assert final.share_text == "Final score: Alpha 2–1 Bravo"


def test_match_page_polls_only_while_live(client, tournament):
    a, b = make_team(tournament, "Alpha"), make_team(tournament, "Bravo")
    m = play(tournament, a, b, 1, 0, status=Match.Status.LIVE)
    MatchEvent.objects.create(match=m, type="goal", player=a.players.first(), team=a, minute=7)
    html = client.get(m.get_absolute_url()).content.decode()
    assert 'hx-trigger="every 30s"' in html and "Live: Alpha 1–0 Bravo" in html
    assert "wa.me" in html
    fragment = client.get(reverse("football:match_live", args=[2027, m.pk])).content.decode()
    assert "<html" not in fragment and "every 30s" in fragment
    m.status = Match.Status.FULL_TIME
    m.save()
    fragment = client.get(reverse("football:match_live", args=[2027, m.pk])).content.decode()
    assert "every 30s" not in fragment and "Full-time" in fragment
    html = client.get(m.get_absolute_url()).content.decode()
    assert "Final score: Alpha 1–0 Bravo" in html
