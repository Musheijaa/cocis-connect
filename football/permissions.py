from __future__ import annotations

from typing import Any

from django.shortcuts import get_object_or_404

from accounts.roles import Role, has_role, is_super_admin

from .models import Team, Tournament


def can_manage_tournament(user: Any, tournament: Tournament) -> bool:
    """Tournament organisers (who hold the Organiser role) and the Super-admin."""
    if not (getattr(user, "is_authenticated", False) and user.is_active):
        return False
    if is_super_admin(user):
        return True
    return has_role(user, Role.ORGANISER) and tournament.organisers.filter(pk=user.pk).exists()


def can_view_tournament(user: Any, tournament: Tournament) -> bool:
    return tournament.is_published or can_manage_tournament(user, tournament)


def can_edit_squad(user: Any, team: Team) -> bool:
    """The captain, until the registration deadline; organisers at any time."""
    if can_manage_tournament(user, team.tournament):
        return True
    return (
        getattr(user, "is_authenticated", False)
        and team.captain_id == user.pk
        and team.status in (Team.Status.PENDING, Team.Status.APPROVED)
        and team.tournament.registration_open()
    )


def can_see_squad_details(user: Any, team: Team) -> bool:
    """Registration numbers are personal data: captain and organisers only."""
    if not getattr(user, "is_authenticated", False):
        return False
    return team.captain_id == user.pk or can_manage_tournament(user, team.tournament)


def tournament_check(rule):
    """Adapt rule(user, tournament) to core.permissions.require (URL kwarg `year`)."""

    def check(user: Any, year: int, **_: Any) -> bool:
        return rule(user, get_object_or_404(Tournament, year=year))

    check.__name__ = f"tournament_check_{rule.__name__}"
    return check
