from django.contrib import admin

from .models import Post


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ("title", "kind", "organisation", "deadline", "status", "pinned", "posted_by")
    list_filter = ("kind", "status", "pinned")
    search_fields = ("title", "organisation", "summary")
    readonly_fields = ("slug", "published_at")
