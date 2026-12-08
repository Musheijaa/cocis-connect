from django.urls import path

from payments.views import donate

from . import views

app_name = "programme"

urlpatterns = [
    path("projects/<slug:slug>/", views.project_detail, name="project"),
    path("projects/<slug:slug>/edit/", views.edit_project, name="edit_project"),
    # Series routes are last in config/urls.py so they never shadow other pages.
    path("<slug:series_slug>/", views.series_page, name="series"),
    path("<slug:series_slug>/fair/", views.fair, name="fair"),
    path("<slug:series_slug>/fair/exhibitors/", views.exhibitors, name="exhibitors"),
    path("<slug:series_slug>/dinner/", views.dinner, name="dinner"),
    path("<slug:series_slug>/get-involved/", views.get_involved, name="get_involved"),
    path("<slug:series_slug>/submit-project/", views.submit_project, name="submit_project"),
    path("<slug:series_slug>/donate/", donate, name="donate"),
]
