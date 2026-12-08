from django.contrib import admin

from .models import AwardCategory, Nominee, PitchSlot, Project


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ("title", "team_name", "programme", "status", "event")
    list_filter = ("status", "programme", "event")
    search_fields = ("title", "team_name", "members")


@admin.register(PitchSlot)
class PitchSlotAdmin(admin.ModelAdmin):
    list_display = ("starts_at", "room", "project", "event")
    list_filter = ("event",)


class NomineeInline(admin.TabularInline):
    model = Nominee
    extra = 0


@admin.register(AwardCategory)
class AwardCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "event", "order", "nominees_published")
    list_filter = ("event",)
    inlines = [NomineeInline]
