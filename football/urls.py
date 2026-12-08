from django.urls import path

from . import views

app_name = "football"

urlpatterns = [
    path("", views.latest, name="latest"),
    path("<int:year>/", views.tournament_page, name="tournament"),
    path("<int:year>/fixtures/", views.fixtures, name="fixtures"),
    path("<int:year>/table/", views.table, name="table"),
    path("<int:year>/knockouts/", views.bracket, name="bracket"),
    path("<int:year>/stats/", views.stats, name="stats"),
    path("<int:year>/teams/", views.teams, name="teams"),
    path("<int:year>/teams/<slug:slug>/", views.team_page, name="team"),
    path("<int:year>/teams/<slug:slug>/squad/", views.edit_squad, name="squad"),
    path("<int:year>/register/", views.register, name="register"),
    path("<int:year>/matches/<int:pk>/", views.match_page, name="match"),
    path("<int:year>/matches/<int:pk>/live/", views.match_live, name="match_live"),
]
