from django.contrib import admin

from .models import Exhibitor, Sponsor, SponsorEnquiry, Sponsorship, SponsorTier


@admin.register(SponsorTier)
class SponsorTierAdmin(admin.ModelAdmin):
    list_display = ("name", "rank", "min_amount_ugx", "max_slots", "placement", "allows_in_kind")
    ordering = ("rank",)


@admin.register(Sponsor)
class SponsorAdmin(admin.ModelAdmin):
    list_display = ("name", "website", "is_sample")
    list_filter = ("is_sample",)
    search_fields = ("name",)


@admin.register(Sponsorship)
class SponsorshipAdmin(admin.ModelAdmin):
    """Read-only here: record sponsorships at /manage/sponsors/ so changes are audited."""

    list_display = ("sponsor", "series", "tier", "amount_ugx", "status")
    list_filter = ("series", "tier", "status")

    def has_change_permission(self, request, obj=None) -> bool:
        return False

    def has_add_permission(self, request) -> bool:
        return False


@admin.register(SponsorEnquiry)
class SponsorEnquiryAdmin(admin.ModelAdmin):
    list_display = ("company", "kind", "contact_name", "email", "handled", "created_at")
    list_filter = ("kind", "handled")


@admin.register(Exhibitor)
class ExhibitorAdmin(admin.ModelAdmin):
    list_display = ("company_name", "booth", "event", "sponsor")
    list_filter = ("event",)
    search_fields = ("company_name", "roles_offered")
