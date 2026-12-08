from django.contrib import admin

from .models import Match, MatchEvent, Player, Team, Tournament


@admin.register(Tournament)
class TournamentAdmin(admin.ModelAdmin):
    list_display = ("series", "year", "format", "starts_on", "ends_on", "is_published")
    filter_horizontal = ("organisers",)


class PlayerInline(admin.TabularInline):
    model = Player
    extra = 0


@admin.register(Team)
class TeamAdmin(admin.ModelAdmin):
    list_display = ("name", "tournament", "group", "status", "captain")
    list_filter = ("tournament", "status", "group")
    inlines = [PlayerInline]


class MatchEventInline(admin.TabularInline):
    model = MatchEvent
    extra = 0


@admin.register(Match)
class MatchAdmin(admin.ModelAdmin):
    list_display = (
        "__str__",
        "tournament",
        "stage",
        "group",
        "kickoff_at",
        "status",
        "home_score",
        "away_score",
    )
    list_filter = ("tournament", "stage", "status")
    inlines = [MatchEventInline]
