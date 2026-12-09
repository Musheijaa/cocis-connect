"""Super-admin view of ticketing. Orders and tickets are read-only here: money changes go
through the Treasurer area so they are audited."""

from django.contrib import admin

from .models import (
    ContributionRoster,
    InstallmentReminder,
    Order,
    OrderLine,
    PaymentNotice,
    Ticket,
    TicketType,
)


@admin.register(TicketType)
class TicketTypeAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "event",
        "price_ugx",
        "quantity_total",
        "sales_start",
        "sales_end",
        "requires_reg_number",
        "counts_toward_contribution",
    )
    list_filter = ("event",)


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request, obj=None) -> bool:
        return False

    def has_change_permission(self, request, obj=None) -> bool:
        return False

    def has_delete_permission(self, request, obj=None) -> bool:
        return False


@admin.register(Order)
class OrderAdmin(ReadOnlyAdmin):
    list_display = (
        "reference",
        "event",
        "buyer_name",
        "total_ugx",
        "status",
        "provider",
        "created_at",
    )
    list_filter = ("status", "provider", "event")
    search_fields = ("reference", "buyer_name", "email")


@admin.register(Ticket)
class TicketAdmin(ReadOnlyAdmin):
    list_display = ("code", "holder_name", "ticket_type", "checked_in_at", "is_void")
    search_fields = ("code", "holder_name", "reg_number")


@admin.register(OrderLine)
class OrderLineAdmin(ReadOnlyAdmin):
    list_display = ("order", "ticket_type", "holder_name", "reg_number", "unit_price_ugx")


@admin.register(ContributionRoster)
class ContributionRosterAdmin(admin.ModelAdmin):
    list_display = ("full_name", "reg_number", "event", "expected_ugx")
    list_filter = ("event",)
    search_fields = ("full_name", "reg_number")


@admin.register(PaymentNotice)
class PaymentNoticeAdmin(ReadOnlyAdmin):
    """Confirm or reject in the Payments area, so the money is recorded and audited."""

    list_display = ("order", "amount_ugx", "method", "transaction_ref", "status", "created_at")
    list_filter = ("status", "method")
    search_fields = ("order__reference", "transaction_ref")


@admin.register(InstallmentReminder)
class InstallmentReminderAdmin(ReadOnlyAdmin):
    list_display = ("order", "kind", "created_at")
    list_filter = ("kind",)
