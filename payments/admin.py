from django.contrib import admin

from .models import Donation, OfflinePayment, Payment


class ReadOnlyAdmin(admin.ModelAdmin):
    """Money records are changed only through the Treasurer pages, which audit every change."""

    def has_add_permission(self, request, obj=None) -> bool:
        return False

    def has_change_permission(self, request, obj=None) -> bool:
        return False

    def has_delete_permission(self, request, obj=None) -> bool:
        return False


@admin.register(Payment)
class PaymentAdmin(ReadOnlyAdmin):
    list_display = (
        "provider",
        "provider_ref",
        "donation",
        "status",
        "amount_ugx",
        "created_at",
    )
    list_filter = ("provider", "status")


@admin.register(OfflinePayment)
class OfflinePaymentAdmin(ReadOnlyAdmin):
    list_display = (
        "amount_ugx",
        "method",
        "donation",
        "sponsorship",
        "recorded_by",
        "created_at",
    )


@admin.register(Donation)
class DonationAdmin(ReadOnlyAdmin):
    list_display = (
        "reference",
        "series",
        "name",
        "amount_ugx",
        "is_anonymous",
        "status",
        "created_at",
    )
    list_filter = ("status", "series")
