from __future__ import annotations

from typing import Any

from django import forms
from django.utils import timezone

from core.forms import ConsentFormMixin
from core.models import SiteSettings

from .models import Match, MatchEvent, Player, Team, Tournament


class TeamForm(ConsentFormMixin, forms.ModelForm):
    class Meta:
        model = Team
        fields = ["name", "programme", "colours"]

    def __init__(self, *args: Any, tournament: Tournament, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.tournament = tournament
        programmes = SiteSettings.load().programme_list
        self.fields["programme"] = forms.ChoiceField(
            choices=[("", "Choose…")]
            + [(p, p) for p in programmes]
            + [("Mixed", "Mixed programmes")],
            required=False,
        )
        self.fields["consent"] = self.fields.pop("consent")

    def clean_name(self) -> str:
        name = self.cleaned_data["name"].strip()
        clash = Team.objects.filter(tournament=self.tournament, name__iexact=name).exclude(
            pk=self.instance.pk
        )
        if clash.exists():
            raise forms.ValidationError("A team with this name is already registered.")
        return name


class SquadForm(forms.Form):
    """One row per player slot (squad_max rows). Blank rows are ignored."""

    def __init__(
        self, *args: Any, team: Team | None, tournament: Tournament, **kwargs: Any
    ) -> None:
        super().__init__(*args, **kwargs)
        self.team, self.tournament = team, tournament
        existing = list(team.players.all()) if team and team.pk else []
        for i in range(tournament.squad_max):
            p = existing[i] if i < len(existing) else None
            self.fields[f"name_{i}"] = forms.CharField(
                label=f"Player {i + 1} name",
                max_length=120,
                required=False,
                initial=p.name if p else "",
            )
            self.fields[f"reg_{i}"] = forms.CharField(
                label=f"Player {i + 1} reg. no.",
                max_length=30,
                required=False,
                initial=p.reg_number if p else "",
            )
            self.fields[f"shirt_{i}"] = forms.IntegerField(
                label=f"Player {i + 1} shirt",
                min_value=1,
                max_value=99,
                required=False,
                initial=p.shirt_number if p else None,
            )

    def rows(self) -> list[tuple[int, forms.BoundField, forms.BoundField, forms.BoundField]]:
        return [
            (i + 1, self[f"name_{i}"], self[f"reg_{i}"], self[f"shirt_{i}"])
            for i in range(self.tournament.squad_max)
        ]

    def clean(self) -> dict[str, Any]:
        cleaned = super().clean()
        players, shirts, regs = [], set(), set()
        for i in range(self.tournament.squad_max):
            name = (cleaned.get(f"name_{i}") or "").strip()
            reg = (cleaned.get(f"reg_{i}") or "").replace(" ", "").upper()
            shirt = cleaned.get(f"shirt_{i}")
            if not (name or reg or shirt):
                continue
            if not (name and reg and shirt):
                self.add_error(f"name_{i}", "Give a name, registration number and shirt number.")
                continue
            if shirt in shirts:
                self.add_error(f"shirt_{i}", f"Shirt {shirt} is used twice.")
            if reg in regs:
                self.add_error(f"reg_{i}", f"{reg} appears twice.")
            shirts.add(shirt)
            regs.add(reg)
            players.append({"name": name, "reg_number": reg, "shirt_number": shirt})
        t = self.tournament
        if not (t.squad_min <= len(players) <= t.squad_max):
            raise forms.ValidationError(
                f"A squad needs {t.squad_min} to {t.squad_max} players; you entered {len(players)}."
            )
        elsewhere = Player.objects.filter(team__tournament=t, reg_number__in=regs).exclude(
            team__status__in=[Team.Status.REJECTED, Team.Status.WITHDRAWN]
        )
        if self.team and self.team.pk:
            elsewhere = elsewhere.exclude(team=self.team)
        taken = sorted(elsewhere.values_list("reg_number", flat=True))
        if taken:
            raise forms.ValidationError(f"Already in another squad: {', '.join(taken)}.")
        cleaned["players"] = players
        return cleaned


class ReviewForm(forms.Form):
    note = forms.CharField(max_length=255, required=False, label="Note to the captain")
    group = forms.ChoiceField(required=False)

    def __init__(self, *args: Any, tournament: Tournament, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["group"].choices = [("", "No group")] + [
            (g, f"Group {g}") for g in tournament.group_list
        ]


class MatchForm(forms.ModelForm):
    kickoff_at = forms.DateTimeField(
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")
    )

    class Meta:
        model = Match
        fields = [
            "stage",
            "group",
            "label",
            "home",
            "away",
            "home_source",
            "away_source",
            "kickoff_at",
            "pitch",
            "next_match",
            "next_slot",
            "loser_next_match",
            "loser_next_slot",
        ]
        help_texts = {
            "home_source": "Knockouts: fill from a group table, e.g. A1 (winner of A) or B2 (runner-up of B).",
        }

    def __init__(self, *args: Any, tournament: Tournament, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        teams = tournament.teams.filter(status=Team.Status.APPROVED)
        self.fields["home"].queryset = teams
        self.fields["away"].queryset = teams
        others = tournament.matches.exclude(stage=Match.Stage.GROUP).exclude(pk=self.instance.pk)
        self.fields["next_match"].queryset = others
        self.fields["loser_next_match"].queryset = others
        self.fields["group"] = forms.ChoiceField(
            choices=[("", "—")] + [(g, g) for g in tournament.group_list], required=False
        )
        if tournament.venue_list:
            self.fields["pitch"] = forms.ChoiceField(
                choices=[(v, v) for v in tournament.venue_list], required=False
            )
        if self.instance.pk:
            self.initial["kickoff_at"] = timezone.localtime(self.instance.kickoff_at)


class ScoreForm(forms.Form):
    home_score = forms.IntegerField(min_value=0, max_value=99)
    away_score = forms.IntegerField(min_value=0, max_value=99)
    home_pens = forms.IntegerField(
        min_value=0, max_value=99, required=False, label="Home penalties"
    )
    away_pens = forms.IntegerField(
        min_value=0, max_value=99, required=False, label="Away penalties"
    )


class EventForm(forms.Form):
    type = forms.ChoiceField(choices=MatchEvent.Type.choices)
    player = forms.ModelChoiceField(queryset=Player.objects.none())
    minute = forms.IntegerField(min_value=0, max_value=130)

    def __init__(self, *args: Any, match: Match, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["player"].queryset = (
            Player.objects.filter(team__in=[t for t in (match.home, match.away) if t])
            .select_related("team")
            .order_by("team__name", "shirt_number")
        )
        self.fields["player"].label_from_instance = (
            lambda p: f"{p.team.name} · {p.shirt_number} {p.name}"
        )


class TournamentForm(forms.ModelForm):
    registration_deadline = forms.DateTimeField(
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")
    )

    class Meta:
        model = Tournament
        fields = [
            "format",
            "starts_on",
            "ends_on",
            "venues",
            "rules",
            "groups",
            "registration_deadline",
            "squad_min",
            "squad_max",
            "player_of_tournament",
            "is_published",
        ]
        widgets = {
            "starts_on": forms.DateInput(attrs={"type": "date"}),
            "ends_on": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["player_of_tournament"].queryset = Player.objects.filter(
            team__tournament=self.instance, team__status=Team.Status.APPROVED
        ).select_related("team")
        if self.instance.pk:
            self.initial["registration_deadline"] = timezone.localtime(
                self.instance.registration_deadline
            )
