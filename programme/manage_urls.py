from django.urls import path

from . import manage_views as views

app_name = "programme_manage"

urlpatterns = [
    path("career-week/<slug:series_slug>/projects/", views.projects, name="projects"),
    path(
        "career-week/<slug:series_slug>/projects/<int:pk>/<str:decision>/",
        views.review_project,
        name="review_project",
    ),
    path("career-week/<slug:series_slug>/pitch-slots/", views.pitch_slots, name="pitch_slots"),
    path("career-week/<slug:series_slug>/exhibitors/", views.exhibitors, name="exhibitors"),
    path("career-week/<slug:series_slug>/awards/", views.award_categories, name="awards"),
    path("career-week/<slug:series_slug>/awards/<int:pk>/", views.nominees, name="nominees"),
]
