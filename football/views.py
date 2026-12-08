"""Public tournament pages (FT-01, FT-03 to FT-10) and team registration (FT-02)."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import groupby
from typing import Any

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django_ratelimit.decorators import ratelimit

from archive.context import series_gallery
from core.pageviews import record_view
from core.sharing import og_context, share_links
from sponsors.visibility import logos_for, presented_by

from . import services
from .forms import SquadForm, TeamForm
from .models import Match, Player, Team, Tournament
from .permissions import (
    can_edit_squad,
    can_manage_tournament,
    can_see_squad_details,
    can_view_tournament,
)
from .standings import tables


@dataclass(frozen=True)
class NavItem:
    key: str
    label: str
    url: str


def _tournament(request: HttpRequest, year: int) -> Tournament:
    tournament = get_object_or_404(Tournament.objects.select_related("series"), year=year)
    if not can_view_tournament(request.user, tournament):
        raise Http404
    return tournament


def _context(request: HttpRequest, t: Tournament, active: str, **extra: Any) -> dict[str, Any]:
    y = t.year
    nav = [
        NavItem("overview", "Overview", reverse("football:tournament", args=[y])),
        NavItem("fixtures", "Fixtures", reverse("football:fixtures", args=[y])),
        NavItem(
            "table", "Table" if not t.has_groups else "Groups", reverse("football:table", args=[y])
        ),
    ]
    if t.has_groups:
        nav.append(NavItem("bracket", "Knockouts", reverse("football:bracket", args=[y])))
    nav += [
        NavItem("stats", "Stats", reverse("football:stats", args=[y])),
        NavItem("teams", "Teams", reverse("football:teams", args=[y])),
    ]
    return {
        "tournament": t,
        "series": t.series,
        "subnav": nav,
        "subnav_active": active,
        "presented_by": presented_by(t.series),
        "sponsor_logos": logos_for(t.series),
        "can_manage": can_manage_tournament(request.user, t),
        **extra,
    }


def latest(request: HttpRequest) -> HttpResponse:
    tournament = Tournament.objects.filter(is_published=True).first()
    if tournament is None:
        raise Http404
    return redirect(tournament)


def tournament_page(request: HttpRequest, year: int) -> HttpResponse:
    t = _tournament(request, year)
    now = timezone.now()
    record_view(request, t.series)
    final = services.final_match(t)
    champ = services.champion(t)
    scorers = list(services.top_scorers(t, limit=5))
    return render(
        request,
        "football/tournament.html",
        _context(
            request,
            t,
            "overview",
            up_next=services.up_next_match(t, now),
            champion=champ,
            final=final,
            top_scorers=scorers,
            top_scorer_goals=scorers[0].goals if scorers else 0,
            tables=tables(t),
            recent=list(
                t.matches.filter(status=Match.Status.FULL_TIME)
                .select_related("home", "away")
                .order_by("-kickoff_at")[:4]
            ),
            registration_open=t.registration_open(now),
            gallery=series_gallery(t.series),
            share=share_links(t.get_absolute_url(), t.name),
            **og_context(t.name, f"Fixtures, results and tables for {t.name}."),
        ),
    )


def fixtures(request: HttpRequest, year: int) -> HttpResponse:
    t = _tournament(request, year)
    matches = t.matches.select_related("home", "away").order_by("kickoff_at", "pk")
    team = None
    slug = request.GET.get("team", "")
    if slug:
        team = get_object_or_404(t.teams.filter(status=Team.Status.APPROVED), slug=slug)
        matches = matches.filter(home=team) | matches.filter(away=team)
    days = [
        (day, list(ms))
        for day, ms in groupby(matches, key=lambda m: timezone.localdate(m.kickoff_at))
    ]
    return render(
        request,
        "football/fixtures.html",
        _context(
            request,
            t,
            "fixtures",
            days=days,
            team=team,
            teams=t.teams.filter(status=Team.Status.APPROVED).order_by("name"),
        ),
    )


def table(request: HttpRequest, year: int) -> HttpResponse:
    t = _tournament(request, year)
    return render(request, "football/table.html", _context(request, t, "table", tables=tables(t)))


def bracket(request: HttpRequest, year: int) -> HttpResponse:
    t = _tournament(request, year)
    knockouts = sorted(
        t.matches.exclude(stage=Match.Stage.GROUP).select_related("home", "away"),
        key=lambda m: (Match.STAGE_ORDER[m.stage], m.kickoff_at, m.pk),
    )
    rounds = [
        (stage, list(ms)) for stage, ms in groupby(knockouts, key=lambda m: m.get_stage_display())
    ]
    return render(request, "football/bracket.html", _context(request, t, "bracket", rounds=rounds))


def stats(request: HttpRequest, year: int) -> HttpResponse:
    t = _tournament(request, year)
    return render(
        request,
        "football/stats.html",
        _context(
            request,
            t,
            "stats",
            top_scorers=services.top_scorers(t, limit=20),
            discipline=services.discipline(t),
        ),
    )


def teams(request: HttpRequest, year: int) -> HttpResponse:
    t = _tournament(request, year)
    return render(
        request,
        "football/teams.html",
        _context(
            request,
            t,
            "teams",
            teams=t.teams.filter(status=Team.Status.APPROVED).order_by("group", "name"),
            my_teams=t.teams.filter(captain=request.user) if request.user.is_authenticated else [],
        ),
    )


def team_page(request: HttpRequest, year: int, slug: str) -> HttpResponse:
    t = _tournament(request, year)
    team = get_object_or_404(t.teams, slug=slug)
    if team.status != Team.Status.APPROVED and not can_see_squad_details(request.user, team):
        raise Http404
    matches = (
        (t.matches.filter(home=team) | t.matches.filter(away=team))
        .select_related("home", "away")
        .order_by("kickoff_at")
    )
    return render(
        request,
        "football/team.html",
        _context(
            request,
            t,
            "teams",
            team=team,
            players=team.players.all(),
            matches=matches,
            show_details=can_see_squad_details(request.user, team),
            can_edit=can_edit_squad(request.user, team),
            **og_context(f"{team.name} · {t.name}", f"Squad and fixtures for {team.name}."),
        ),
    )


def match_page(request: HttpRequest, year: int, pk: int) -> HttpResponse:
    t = _tournament(request, year)
    match = get_object_or_404(t.matches.select_related("home", "away"), pk=pk)
    return render(
        request,
        "football/match.html",
        _context(
            request,
            t,
            "fixtures",
            match=match,
            events=match.events.select_related("player", "team", "match"),
            share=share_links(match.get_absolute_url(), match.share_text),
            **og_context(match.share_text, f"{match.stage_label} · {t.name}"),
        ),
    )


def match_live(request: HttpRequest, year: int, pk: int) -> HttpResponse:
    """FT-04: the score panel alone, polled by HTMX every 30 s while the match is live."""
    t = _tournament(request, year)
    match = get_object_or_404(t.matches.select_related("home", "away"), pk=pk)
    return render(
        request,
        "football/partials/scoreboard.html",
        {
            "tournament": t,
            "match": match,
            "events": match.events.select_related("player", "team", "match"),
        },
    )


@login_required
@ratelimit(key="user", rate="10/h", method="POST", block=True)
def register(request: HttpRequest, year: int) -> HttpResponse:
    t = _tournament(request, year)
    if not t.registration_open():
        messages.info(request, "Team registration has closed.")
        return redirect("football:teams", year=t.year)
    team_form = TeamForm(request.POST or None, tournament=t)
    squad = SquadForm(request.POST or None, team=None, tournament=t)
    if request.method == "POST" and team_form.is_valid() and squad.is_valid():
        with transaction.atomic():
            team = team_form.save(commit=False)
            team.tournament, team.captain = t, request.user
            team.save()
            Player.objects.bulk_create(
                Player(team=team, **p) for p in squad.cleaned_data["players"]
            )
        services.notify_team_registered(team)
        messages.success(request, f"{team.name} is registered. The organisers will review it.")
        return redirect(team)
    return render(
        request,
        "football/register.html",
        _context(request, t, "teams", form=team_form, squad=squad),
    )


@login_required
@ratelimit(key="user_or_ip", rate="30/h", method="POST", block=True)
def edit_squad(request: HttpRequest, year: int, slug: str) -> HttpResponse:
    t = _tournament(request, year)
    team = get_object_or_404(t.teams, slug=slug)
    if not can_edit_squad(request.user, team):
        raise Http404
    squad = SquadForm(request.POST or None, team=team, tournament=t)
    if request.method == "POST" and squad.is_valid():
        try:
            _save_squad(team, squad.cleaned_data["players"])
        except IntegrityError:
            squad.add_error(
                None,
                "A player with goals or cards still holds one of these shirt numbers. "
                "Keep their number, or ask the organisers.",
            )
        else:
            messages.success(request, "Squad saved.")
            return redirect(team)
    return render(
        request, "football/squad.html", _context(request, t, "teams", team=team, squad=squad)
    )


@transaction.atomic
def _save_squad(team: Team, players: list[dict]) -> None:
    used = set(team.match_events.values_list("player_id", flat=True))
    keep = {p["reg_number"] for p in players}
    # Players with recorded goals or cards stay, so match history is kept.
    team.players.exclude(reg_number__in=keep).exclude(pk__in=used).delete()
    for p in players:
        Player.objects.update_or_create(
            team=team,
            reg_number=p["reg_number"],
            defaults={"name": p["name"], "shirt_number": p["shirt_number"]},
        )
