from django.urls import path

from . import views

app_name = "archive_manage"

urlpatterns = [
    path("events/<slug:slug>/gallery/", views.event_gallery, name="event_gallery"),
    path("football/<int:year>/gallery/", views.tournament_gallery, name="tournament_gallery"),
    path("gallery/<int:pk>/delete/", views.photo_delete, name="photo_delete"),
    path("impact/", views.impact_index, name="impact_index"),
    path("impact/event/<slug:slug>/", views.impact_event, name="impact_event"),
    path("impact/series/<slug:slug>/", views.impact_series, name="impact_series"),
]
