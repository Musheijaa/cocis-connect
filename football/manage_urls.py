from django.urls import path

from . import manage_views as views

app_name = "football_manage"

urlpatterns = [
    path("football/<int:year>/", views.dashboard, name="dashboard"),
    path("football/<int:year>/settings/", views.settings_view, name="settings"),
    path("football/<int:year>/fill-knockouts/", views.fill_knockouts, name="fill_knockouts"),
    path("football/<int:year>/teams/<slug:slug>/", views.team_review, name="team"),
    path("football/<int:year>/matches/new/", views.match_form, name="match_new"),
    path("football/<int:year>/matches/<int:pk>/", views.match_console, name="match"),
    path("football/<int:year>/matches/<int:pk>/edit/", views.match_form, name="match_edit"),
    path(
        "football/<int:year>/matches/<int:pk>/events/<int:event_pk>/delete/",
        views.event_delete,
        name="event_delete",
    ),
]
