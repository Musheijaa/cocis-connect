from django.contrib import admin

from .models import ElectionInfo, ElectionPosition


@admin.register(ElectionInfo)
class ElectionInfoAdmin(admin.ModelAdmin):
    list_display = ("event", "results_url")


@admin.register(ElectionPosition)
class ElectionPositionAdmin(admin.ModelAdmin):
    list_display = ("title", "event", "order")
    list_filter = ("event",)
