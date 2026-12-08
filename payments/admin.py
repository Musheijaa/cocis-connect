from django.contrib import admin

from tickets.admin import ReadOnlyAdmin

from .models import Donation, OfflinePayment, Payment


@admin.register(Payment)
class PaymentAdmin(ReadOnlyAdmin):
    list_display = (
        "provider",
        "provider_ref",
        "order",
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
        "order",
        "donation",
        "roster_entry",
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
