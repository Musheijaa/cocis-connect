"""CoCIS Football Tournament (spec §7A). One Tournament per football series (year)."""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

from core.models import TimeStampedModel
from core.validators import validate_image_upload
from events.models import EventSeries


class Tournament(TimeStampedModel):
    class Format(models.TextChoices):
        GROUPS_KNOCKOUT = "groups", "Groups, then knockout"
        LEAGUE = "league", "League (everyone plays everyone)"

    series = models.OneToOneField(EventSeries, on_delete=models.PROTECT, related_name="tournament")
    year = models.PositiveSmallIntegerField(unique=True)
    format = models.CharField(max_length=10, choices=Format.choices, default=Format.GROUPS_KNOCKOUT)
    starts_on = models.DateField()
    ends_on = models.DateField()
    venues = models.TextField(blank=True, help_text="Pitches, one per line.")
    rules = models.TextField(blank=True)
    groups = models.CharField(
        max_length=50, default="A,B", blank=True, help_text="Group names, comma-separated."
    )
    registration_deadline = models.DateTimeField()
    squad_min = models.PositiveSmallIntegerField(default=7)
    squad_max = models.PositiveSmallIntegerField(default=15)
    organisers = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name="football_tournaments",
        help_text="Organisers who approve teams and enter results.",
    )
    is_published = models.BooleanField(default=False)
    player_of_tournament = models.ForeignKey(
        "Player", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["-year"]

    def __str__(self) -> str:
        return self.series.name

    def clean(self) -> None:
        if self.series_id and self.series.kind != EventSeries.Kind.FOOTBALL:
            raise ValidationError({"series": "Choose a football series."})
        if self.starts_on and self.ends_on and self.ends_on < self.starts_on:
            raise ValidationError({"ends_on": "The tournament can't end before it starts."})
        if self.squad_min and self.squad_max and self.squad_max < self.squad_min:
            raise ValidationError({"squad_max": "Must be at least the minimum squad size."})

    def get_absolute_url(self) -> str:
        return reverse("football:tournament", args=[self.year])

    @property
    def name(self) -> str:
        return self.series.name

    @property
    def group_list(self) -> list[str]:
        return [g.strip() for g in self.groups.split(",") if g.strip()]

    @property
    def venue_list(self) -> list[str]:
        return [v.strip() for v in self.venues.splitlines() if v.strip()]

    @property
    def has_groups(self) -> bool:
        return self.format == self.Format.GROUPS_KNOCKOUT

    def registration_open(self, now=None) -> bool:
        return (now or timezone.now()) < self.registration_deadline


class Team(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Not approved"
        WITHDRAWN = "withdrawn", "Withdrawn"

    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE, related_name="teams")
    name = models.CharField(max_length=80)
    slug = models.SlugField(max_length=90)
    programme = models.CharField(max_length=120, blank=True)
    colours = models.CharField(max_length=60, blank=True, help_text="e.g. Green and white")
    captain = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="captained_teams",
    )
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    review_note = models.CharField(max_length=255, blank=True)
    group = models.CharField(max_length=10, blank=True)
    logo = models.ImageField(
        upload_to="football/teams/", blank=True, validators=[validate_image_upload]
    )
    logo_alt = models.CharField(max_length=150, blank=True)

    class Meta:
        ordering = ["group", "name"]
        constraints = [
            models.UniqueConstraint(fields=["tournament", "slug"], name="unique_team_slug"),
            models.UniqueConstraint(fields=["tournament", "name"], name="unique_team_name"),
        ]

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs) -> None:
        if not self.slug:
            base = slugify(self.name)[:80] or "team"
            slug, n = base, 2
            siblings = Team.objects.filter(tournament_id=self.tournament_id).exclude(pk=self.pk)
            while siblings.filter(slug=slug).exists():
                slug, n = f"{base}-{n}", n + 1
            self.slug = slug
        super().save(*args, **kwargs)

    def clean(self) -> None:
        if self.logo and not self.logo_alt.strip():
            raise ValidationError({"logo_alt": "Describe the logo for screen readers."})

    def get_absolute_url(self) -> str:
        return reverse("football:team", args=[self.tournament.year, self.slug])


class Player(TimeStampedModel):
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="players")
    name = models.CharField(max_length=120)
    # Personal data: shown only to the team's captain and the tournament organisers.
    reg_number = models.CharField(max_length=30)
    shirt_number = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["shirt_number"]
        constraints = [
            models.UniqueConstraint(fields=["team", "shirt_number"], name="unique_shirt_number"),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.team})"


class Match(TimeStampedModel):
    class Stage(models.TextChoices):
        GROUP = "group", "Group stage"
        R16 = "r16", "Round of 16"
        QF = "qf", "Quarter-final"
        SF = "sf", "Semi-final"
        THIRD = "3rd", "Third-place play-off"
        FINAL = "final", "Final"

    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        LIVE = "live", "Live"
        HALF_TIME = "half_time", "Half-time"
        FULL_TIME = "full_time", "Full-time"
        POSTPONED = "postponed", "Postponed"

    class Slot(models.TextChoices):
        HOME = "home", "Home"
        AWAY = "away", "Away"

    KNOCKOUT_STAGES = (Stage.R16, Stage.QF, Stage.SF, Stage.THIRD, Stage.FINAL)
    STAGE_ORDER = {s: i for i, s in enumerate(Stage.values)}

    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE, related_name="matches")
    stage = models.CharField(max_length=10, choices=Stage.choices, default=Stage.GROUP)
    group = models.CharField(max_length=10, blank=True)
    label = models.CharField(max_length=40, blank=True, help_text="e.g. Semi-final 1")
    home = models.ForeignKey(
        Team, null=True, blank=True, on_delete=models.PROTECT, related_name="home_matches"
    )
    away = models.ForeignKey(
        Team, null=True, blank=True, on_delete=models.PROTECT, related_name="away_matches"
    )
    # Knockout slots filled from group tables, e.g. "A1" = winner of group A.
    home_source = models.CharField(max_length=10, blank=True)
    away_source = models.CharField(max_length=10, blank=True)
    kickoff_at = models.DateTimeField()
    pitch = models.CharField(max_length=80, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.SCHEDULED)
    home_score = models.PositiveSmallIntegerField(default=0)
    away_score = models.PositiveSmallIntegerField(default=0)
    home_pens = models.PositiveSmallIntegerField(null=True, blank=True)
    away_pens = models.PositiveSmallIntegerField(null=True, blank=True)
    next_match = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="feeders"
    )
    next_slot = models.CharField(max_length=4, choices=Slot.choices, blank=True)
    loser_next_match = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="loser_feeders"
    )
    loser_next_slot = models.CharField(max_length=4, choices=Slot.choices, blank=True)

    class Meta:
        ordering = ["kickoff_at", "pk"]
        verbose_name_plural = "matches"

    def __str__(self) -> str:
        return f"{self.home_name} v {self.away_name}"

    def clean(self) -> None:
        if self.home_id and self.home_id == self.away_id:
            raise ValidationError("A team can't play itself.")
        if self.next_match_id and not self.next_slot:
            raise ValidationError({"next_slot": "Choose which side the winner takes."})
        if self.loser_next_match_id and not self.loser_next_slot:
            raise ValidationError({"loser_next_slot": "Choose which side the loser takes."})

    def get_absolute_url(self) -> str:
        return reverse("football:match", args=[self.tournament.year, self.pk])

    @property
    def is_knockout(self) -> bool:
        return self.stage in self.KNOCKOUT_STAGES

    @property
    def is_live(self) -> bool:
        return self.status in (self.Status.LIVE, self.Status.HALF_TIME)

    @property
    def has_score(self) -> bool:
        return self.status in (self.Status.LIVE, self.Status.HALF_TIME, self.Status.FULL_TIME)

    @property
    def went_to_penalties(self) -> bool:
        return self.home_pens is not None and self.away_pens is not None

    @property
    def home_name(self) -> str:
        return self.home.name if self.home else (self.source_label(self.home_source) or "TBC")

    @property
    def away_name(self) -> str:
        return self.away.name if self.away else (self.source_label(self.away_source) or "TBC")

    @staticmethod
    def source_label(source: str) -> str:
        if len(source) >= 2 and source[-1].isdigit():
            place = {"1": "Winner", "2": "Runner-up"}.get(source[-1], f"No. {source[-1]}")
            return f"{place} Group {source[:-1]}"
        return ""

    @property
    def stage_label(self) -> str:
        if self.label:
            return self.label
        if self.stage == self.Stage.GROUP and self.group:
            return f"Group {self.group}"
        return self.get_stage_display()

    def winner(self) -> Team | None:
        """Full-time winner, using penalties for a drawn knockout. None for a draw."""
        if self.status != self.Status.FULL_TIME or not (self.home and self.away):
            return None
        if self.home_score != self.away_score:
            return self.home if self.home_score > self.away_score else self.away
        if self.is_knockout and self.went_to_penalties and self.home_pens != self.away_pens:
            return self.home if self.home_pens > self.away_pens else self.away
        return None

    def loser(self) -> Team | None:
        winner = self.winner()
        if winner is None:
            return None
        return self.away if winner == self.home else self.home

    @property
    def score_text(self) -> str:
        text = f"{self.home_score}–{self.away_score}"
        if self.went_to_penalties:
            text += f" ({self.home_pens}–{self.away_pens} pens)"
        return text

    @property
    def share_text(self) -> str:
        """FT-10: WhatsApp share line."""
        if self.status == self.Status.FULL_TIME:
            return f"Final score: {self.home_name} {self.score_text} {self.away_name}"
        if self.is_live:
            state = "HT" if self.status == self.Status.HALF_TIME else "Live"
            return f"{state}: {self.home_name} {self.home_score}–{self.away_score} {self.away_name}"
        when = timezone.localtime(self.kickoff_at)
        return f"{self.home_name} v {self.away_name}, {when:%a %-d %b, %H:%M} EAT"


class MatchEvent(TimeStampedModel):
    class Type(models.TextChoices):
        GOAL = "goal", "Goal"
        OWN_GOAL = "own_goal", "Own goal"
        YELLOW = "yellow", "Yellow card"
        RED = "red", "Red card"

    match = models.ForeignKey(Match, on_delete=models.CASCADE, related_name="events")
    type = models.CharField(max_length=10, choices=Type.choices)
    player = models.ForeignKey(Player, on_delete=models.PROTECT, related_name="match_events")
    # The player's team (for an own goal, the team that conceded).
    team = models.ForeignKey(Team, on_delete=models.PROTECT, related_name="match_events")
    minute = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["minute", "pk"]

    def __str__(self) -> str:
        return f"{self.minute}' {self.get_type_display()} {self.player.name}"

    @property
    def scoring_team_id(self) -> int | None:
        if self.type == self.Type.GOAL:
            return self.team_id
        if self.type == self.Type.OWN_GOAL:
            return self.match.away_id if self.team_id == self.match.home_id else self.match.home_id
        return None
