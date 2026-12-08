from django.contrib import admin

from .models import Exhibitor, Sponsor


@admin.register(Sponsor)
class SponsorAdmin(admin.ModelAdmin):
    list_display = ("name", "website", "is_sample")
    list_filter = ("is_sample",)
    search_fields = ("name",)


@admin.register(Exhibitor)
class ExhibitorAdmin(admin.ModelAdmin):
    list_display = ("company_name", "booth", "event", "sponsor")
    list_filter = ("event",)
    search_fields = ("company_name", "roles_offered")
