from django.contrib import admin

from .models import Post


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    """The everyday place to post is Manage → Student Hub; this is the Super-admin's backup."""

    list_display = ("title", "kind", "organisation", "deadline", "status", "pinned", "posted_by")
    list_filter = ("kind", "status", "pinned")
    search_fields = ("title", "organisation", "summary")
    readonly_fields = ("slug", "published_at", "posted_by")

    def save_model(self, request, obj, form, change) -> None:
        if not change:
            obj.posted_by = request.user
        super().save_model(request, obj, form, change)
