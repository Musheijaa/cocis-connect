from django.contrib import admin

from core.models import Question

from .models import RSVP, Announcement, Event, EventSeries, Flyer, ProgrammeItem, ReminderSent


class QuestionInline(admin.StackedInline):
    model = Question
    extra = 0
    fields = ("question", "answer", "order")


@admin.register(EventSeries)
class EventSeriesAdmin(admin.ModelAdmin):
    inlines = [QuestionInline]
    list_display = ("name", "kind", "year", "slug")
    list_filter = ("kind", "year")
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ("name",)


class ProgrammeItemInline(admin.TabularInline):
    model = ProgrammeItem
    extra = 0


class AnnouncementInline(admin.StackedInline):
    model = Announcement
    extra = 0


class FlyerInline(admin.TabularInline):
    model = Flyer
    extra = 0
    fields = ("image", "label", "alt_text", "order")


@admin.register(Flyer)
class FlyerAdmin(admin.ModelAdmin):
    list_display = ("event", "label", "order")
    list_filter = ("event",)


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    """Super-admin view. Status changes should go through /manage/ so they are audited and
    emailed; here status, approval and publication fields are read-only."""

    list_display = ("title", "series", "type", "starts_at", "status", "owner")
    list_filter = ("status", "type", "series")
    search_fields = ("title", "venue", "summary")
    date_hierarchy = "starts_at"
    readonly_fields = (
        "slug",
        "status",
        "approved_by",
        "published_at",
        "rejection_reason",
        "cancellation_reason",
        "created_at",
        "updated_at",
    )
    filter_horizontal = ("co_organisers",)
    inlines = [ProgrammeItemInline, AnnouncementInline, FlyerInline]


@admin.register(RSVP)
class RSVPAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "event", "attended", "created_at")
    list_filter = ("event", "attended")
    search_fields = ("name", "email", "reg_number")


@admin.register(ReminderSent)
class ReminderSentAdmin(admin.ModelAdmin):
    list_display = ("event", "recipient_email", "kind", "at")
    list_filter = ("kind",)

    def has_change_permission(self, request, obj=None) -> bool:
        return False
