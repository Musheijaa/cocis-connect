from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    ordering = ("email",)
    list_display = ("email", "full_name", "programme", "year", "is_candidate", "is_staff")
    list_filter = ("groups", "is_candidate", "is_staff", "is_superuser", "is_active")
    search_fields = ("email", "full_name", "reg_number")
    readonly_fields = ("created_at", "updated_at", "last_login")
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Profile", {"fields": ("full_name", "phone", "reg_number", "programme", "year")}),
        (
            "Roles",
            {
                "fields": ("groups", "is_candidate", "is_active", "is_staff", "is_superuser"),
                "description": "Roles are groups: Organiser, Treasurer, Approver, Election "
                "Officer. Super-admin = superuser. Every change is written to the audit log.",
            },
        ),
        ("Dates", {"fields": ("last_login", "created_at", "updated_at")}),
    )
    add_fieldsets = (
        (None, {"classes": ("wide",), "fields": ("email", "full_name", "password1", "password2")}),
    )
    filter_horizontal = ("groups",)
