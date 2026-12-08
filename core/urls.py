from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.home, name="home"),
    path("privacy/", views.privacy, name="privacy"),
    path("search/", views.search_page, name="search"),
    path("manage/", views.manage_dashboard, name="manage"),
    path("healthz/", views.health, name="health"),
]
