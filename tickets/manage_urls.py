from django.urls import path

from . import manage_views as views

app_name = "tickets_manage"

urlpatterns = [
    path("checkin/<slug:slug>/", views.checkin, name="checkin"),
]
