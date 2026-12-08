"""Organiser area for a tournament: settings, team approvals, fixtures, live results."""

from __future__ import annotations

from django.contrib import messages
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.permissions import require

from . import services
from .forms import EventForm, MatchForm, ReviewForm, ScoreForm, TournamentForm
from .models import Match, MatchEvent, Team, Tournament
from .permissions import can_manage_tournament, tournament_check

manage = require(tournament_check(can_manage_tournament))


def _t(year: int) -> Tournament:
    return get_object_or_404(Tournament.objects.select_related("series"), year=year)


@manage
def dashboard(request: HttpRequest, year: int) -> HttpResponse:
    t = _t(year)
    order = {
        Team.Status.PENDING: 0,
        Team.Status.APPROVED: 1,
        Team.Status.REJECTED: 2,
        Team.Status.WITHDRAWN: 3,
    }
    return render(
        request,
        "football/manage/dashboard.html",
        {
            "tournament": t,
            "teams": sorted(
                t.teams.select_related("captain"), key=lambda x: (order[x.status], x.group, x.name)
            ),
            "matches": t.matches.select_related("home", "away").order_by("kickoff_at", "pk"),
        },
    )


@manage
def settings_view(request: HttpRequest, year: int) -> HttpResponse:
    t = _t(year)
    form = TournamentForm(request.POST or None, instance=t)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Tournament settings saved.")
        return redirect("football_manage:dashboard", year=t.year)
    return render(
        request,
        "football/manage/form.html",
        {"tournament": t, "form": form, "title": "Tournament settings"},
    )


@manage
def team_review(request: HttpRequest, year: int, slug: str) -> HttpResponse:
    t = _t(year)
    team = get_object_or_404(t.teams.select_related("captain"), slug=slug)
    form = ReviewForm(
        request.POST or None, tournament=t, initial={"group": team.group, "note": team.review_note}
    )
    if request.method == "POST" and form.is_valid():
        decision = request.POST.get("decision")
        if decision in ("approve", "reject"):
            services.review_team(
                team,
                approve=decision == "approve",
                note=form.cleaned_data["note"],
                group=form.cleaned_data["group"],
                actor=request.user,
            )
            messages.success(
                request, f"{team.name}: {'approved' if decision == 'approve' else 'not approved'}."
            )
            return redirect("football_manage:dashboard", year=t.year)
    return render(
        request,
        "football/manage/team.html",
        {"tournament": t, "team": team, "players": team.players.all(), "form": form},
    )


@manage
def match_form(request: HttpRequest, year: int, pk: int | None = None) -> HttpResponse:
    t = _t(year)
    match = get_object_or_404(t.matches, pk=pk) if pk else Match(tournament=t)
    form = MatchForm(request.POST or None, instance=match, tournament=t)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        messages.success(request, "Match saved.")
        return redirect("football_manage:match", year=t.year, pk=saved.pk)
    return render(
        request,
        "football/manage/form.html",
        {
            "tournament": t,
            "form": form,
            "title": "Edit match" if pk else "New match",
        },
    )


@manage
def match_console(request: HttpRequest, year: int, pk: int) -> HttpResponse:
    t = _t(year)
    match = get_object_or_404(t.matches.select_related("home", "away"), pk=pk)
    score_form = ScoreForm(
        initial={
            "home_score": match.home_score,
            "away_score": match.away_score,
            "home_pens": match.home_pens,
            "away_pens": match.away_pens,
        }
    )
    event_form = EventForm(match=match)
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "status":
                services.set_status(match, request.POST.get("status", ""), request.user)
            elif action == "score":
                score_form = ScoreForm(request.POST)
                if score_form.is_valid():
                    d = score_form.cleaned_data
                    services.set_score(
                        match,
                        home=d["home_score"],
                        away=d["away_score"],
                        home_pens=d["home_pens"],
                        away_pens=d["away_pens"],
                        actor=request.user,
                    )
            elif action == "event":
                event_form = EventForm(request.POST, match=match)
                if event_form.is_valid():
                    d = event_form.cleaned_data
                    services.record_event(
                        match,
                        type=d["type"],
                        player=d["player"],
                        minute=d["minute"],
                        actor=request.user,
                    )
                    event_form = EventForm(match=match)
        except services.FootballError as exc:
            messages.error(request, str(exc))
        else:
            if not (score_form.errors or event_form.errors):
                return redirect("football_manage:match", year=t.year, pk=match.pk)
        match.refresh_from_db()
    return render(
        request,
        "football/manage/match.html",
        {
            "tournament": t,
            "match": match,
            "score_form": score_form,
            "event_form": event_form,
            "events": match.events.select_related("player", "team", "match"),
            "statuses": Match.Status.choices,
        },
    )


@require_POST
@manage
def event_delete(request: HttpRequest, year: int, pk: int, event_pk: int) -> HttpResponse:
    t = _t(year)
    event = get_object_or_404(MatchEvent, pk=event_pk, match__pk=pk, match__tournament=t)
    try:
        services.delete_event(event, request.user)
    except services.FootballError as exc:
        messages.error(request, str(exc))
    return redirect("football_manage:match", year=t.year, pk=pk)


@require_POST
@manage
def fill_knockouts(request: HttpRequest, year: int) -> HttpResponse:
    t = _t(year)
    filled = services.fill_knockouts_from_groups(t, request.user)
    if filled:
        messages.success(
            request,
            f"Filled {filled} knockout slot{'s' if filled != 1 else ''} from the group tables.",
        )
    else:
        messages.info(request, "Nothing to fill yet: each group must finish all its matches first.")
    return redirect("football_manage:dashboard", year=t.year)
