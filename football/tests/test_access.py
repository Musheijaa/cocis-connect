"""FT-02 registration, organiser-only management, personal data on squads."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from core.models import AuditLog, EmailOutbox
from football.models import Team

from .conftest import make_team

pytestmark = pytest.mark.django_db


def squad_data(rows, consent=True, name="Byte Strikers"):
    data = {"name": name, "programme": "", "colours": "Green"}
    if consent:
        data["consent"] = "on"
    for i, (pname, reg, shirt) in enumerate(rows):
        data.update({f"name_{i}": pname, f"reg_{i}": reg, f"shirt_{i}": shirt})
    return data


def test_management_is_for_this_tournaments_organisers(
    client, tournament, organiser, other_organiser, student, super_admin
):
    url = reverse("football_manage:dashboard", args=[2027])
    for user, code in (
        (organiser, 200),
        (super_admin, 200),
        (other_organiser, 403),
        (student, 403),
    ):
        client.force_login(user)
        assert client.get(url).status_code == code


def test_unpublished_tournament_hidden_from_public(client, tournament, organiser):
    tournament.is_published = False
    tournament.save()
    assert client.get(tournament.get_absolute_url()).status_code == 404
    client.force_login(organiser)
    assert client.get(tournament.get_absolute_url()).status_code == 200


def test_registration_numbers_hidden_from_public(client, tournament, organiser, student):
    team = make_team(tournament, "Alpha", captain=student)
    reg = team.players.first().reg_number
    assert reg not in client.get(team.get_absolute_url()).content.decode()
    for user in (student, organiser):
        client.force_login(user)
        assert reg in client.get(team.get_absolute_url()).content.decode()


def test_register_team_pending_until_approved(client, tournament, student, organiser):
    url = reverse("football:register", args=[2027])
    assert client.get(url).status_code == 302  # login required
    client.force_login(student)
    rows = [("Ann K", "23/U/1", 1), ("Ben O", "23/U/2", 2)]
    assert client.post(url, squad_data(rows, consent=False)).status_code == 200
    assert client.post(url, squad_data(rows[:1])).status_code == 200  # below squad_min
    response = client.post(url, squad_data([("Ann K", "23/U/1", 1), ("Ben O", "23/U/1", 1)]))
    assert "appears twice" in response.content.decode() and not Team.objects.exists()
    response = client.post(url, squad_data(rows))
    team = Team.objects.get()
    assert (
        response.status_code == 302
        and team.status == Team.Status.PENDING
        and team.captain == student
    )
    assert team.players.count() == 2
    assert EmailOutbox.objects.filter(
        to=[organiser.email], subject__contains="Byte Strikers"
    ).exists()
    client.logout()
    assert (
        "Byte Strikers" not in client.get(reverse("football:teams", args=[2027])).content.decode()
    )
    # The same player can't be in two squads.
    client.force_login(student)
    response = client.post(
        url, squad_data([("Ann K", "23/U/1", 1), ("Cal M", "23/U/3", 2)], name="Second XI")
    )
    assert "Already in another squad: 23/U/1" in response.content.decode()


def test_organiser_approves_with_group_and_captain_is_told(client, tournament, organiser, student):
    team = Team.objects.create(tournament=tournament, name="Gamma", captain=student)
    client.force_login(organiser)
    client.post(
        reverse("football_manage:team", args=[2027, team.slug]),
        {"decision": "approve", "group": "A", "note": "Welcome"},
    )
    team.refresh_from_db()
    assert team.status == Team.Status.APPROVED and team.group == "A"
    assert AuditLog.objects.filter(action="football.team_reviewed", actor=organiser).exists()
    assert EmailOutbox.objects.filter(to=[student.email]).exists()


def test_squad_edits_captain_only_and_closed_after_deadline(
    client, tournament, student, other_organiser
):
    team = make_team(tournament, "Alpha", captain=student)
    url = reverse("football:squad", args=[2027, team.slug])
    client.force_login(other_organiser)
    assert client.get(url).status_code == 404
    client.force_login(student)
    assert client.get(url).status_code == 200
    rows = {
        "name_0": "New Name",
        "reg_0": "ALP/0",
        "shirt_0": 9,
        "name_1": "Second",
        "reg_1": "X/1",
        "shirt_1": 2,
    }
    assert client.post(url, rows).status_code == 302
    assert sorted(team.players.values_list("name", flat=True)) == ["New Name", "Second"]
    tournament.registration_deadline = timezone.now() - timedelta(minutes=1)
    tournament.save()
    assert client.get(url).status_code == 404
    assert client.get(reverse("football:register", args=[2027])).status_code == 302


def test_every_public_page_renders(client, tournament):
    a = make_team(tournament, "Alpha")
    make_team(tournament, "Bravo", group="B")
    for name in ("tournament", "fixtures", "table", "bracket", "stats", "teams"):
        assert client.get(reverse(f"football:{name}", args=[2027])).status_code == 200
    assert (
        client.get(reverse("football:fixtures", args=[2027]) + f"?team={a.slug}").status_code == 200
    )
    assert client.get(reverse("football:latest")).url == tournament.get_absolute_url()
    assert client.get(tournament.series.get_absolute_url()).status_code == 200
    assert client.get(f"/{tournament.series.slug}/").url == tournament.get_absolute_url()


def test_seed_builds_the_spec_tournament(db):
    from django.core.management import call_command

    from football.models import Match

    call_command("seed", i_know_this_is_not_production=True)
    call_command("seed", i_know_this_is_not_production=True)  # idempotent
    t = Team.objects.first().tournament
    # One team per programme and year (PLAN.md): BSSE 1-4, BIST 1-3, CS 1-3, BLIS 1-3.
    names = set(t.teams.values_list("name", flat=True))
    expected = {f"BSSE Year {y}" for y in (1, 2, 3, 4)} | {
        f"{c} Year {y}" for c in ("BIST", "CS", "BLIS") for y in (1, 2, 3)
    }
    assert names == expected and t.group_list == ["A", "B", "C", "D"]
    for g in t.group_list:  # no group has two teams from one programme
        codes = [n.split()[0] for n in t.teams.filter(group=g).values_list("name", flat=True)]
        assert len(codes) == len(set(codes))
    group = t.matches.filter(stage=Match.Stage.GROUP)
    assert group.count() == 15 and group.filter(status=Match.Status.FULL_TIME).count() == 10
    qf = t.matches.filter(stage=Match.Stage.QF)
    assert qf.count() == 4 and all(m.next_match.stage == Match.Stage.SF for m in qf)
    assert t.matches.filter(stage=Match.Stage.SF).count() == 2
    assert t.matches.filter(stage=Match.Stage.FINAL).count() == 1
