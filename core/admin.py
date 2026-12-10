from django.contrib import admin
from django.http import HttpRequest

from .models import AuditLog, EmailOutbox, HeroSlide, Question, SiteSettings


@admin.register(SiteSettings)
class SiteSettingsAdmin(admin.ModelAdmin):
    fieldsets = (
        (
            "Site",
            {
                "fields": (
                    "site_name",
                    "tagline",
                    "contact_email",
                    "contact_phone",
                    "postal_address",
                    "about",
                    "featured_series",
                )
            },
        ),
        (
            "Branding (shown only when 'branding enabled' is ticked)",
            {
                "fields": (
                    "organisation_name",
                    "brand_primary",
                    "brand_accent",
                    "brand_dark",
                    "brand_highlight",
                    "brand_logo",
                    "brand_logo_alt",
                )
            },
        ),
        (
            "Social links",
            {
                "fields": (
                    "facebook_url",
                    "x_url",
                    "instagram_url",
                    "linkedin_url",
                    "whatsapp_url",
                    "hub_group_url",
                )
            },
        ),
        (
            "Switches",
            {
                "fields": (
                    "branding_enabled",
                    "show_sponsorship_bar",
                    "show_contribution_bar",
                    "signup_email_domain",
                    "programmes",
                )
            },
        ),
        (
            "Payments and donations",
            {
                "fields": (
                    "donation_presets",
                    "donation_minimum_ugx",
                    "manual_payment_instructions",
                )
            },
        ),
    )

    def has_add_permission(self, request: HttpRequest) -> bool:
        return not SiteSettings.objects.exists()

    def has_delete_permission(self, request: HttpRequest, obj=None) -> bool:
        return False


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("at", "actor", "action", "object_type", "object_id")
    list_filter = ("action", "object_type")
    search_fields = ("object_id", "actor__email", "action")
    date_hierarchy = "at"

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj=None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj=None) -> bool:
        return False


@admin.register(EmailOutbox)
class EmailOutboxAdmin(admin.ModelAdmin):
    list_display = ("created_at", "subject", "attempts", "sent_at", "last_error")
    list_filter = ("sent_at",)
    search_fields = ("subject",)
    readonly_fields = [f.name for f in EmailOutbox._meta.fields]

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False


@admin.register(HeroSlide)
class HeroSlideAdmin(admin.ModelAdmin):
    list_display = ("__str__", "order", "is_active")
    list_editable = ("order", "is_active")
    fields = ("image", "alt_text", "caption", "credit", "credit_url", "order", "is_active")


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ("question", "series", "order")
    list_filter = ("series",)
    list_editable = ("order",)
