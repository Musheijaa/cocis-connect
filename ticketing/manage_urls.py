from django.urls import path

from . import views

app_name = "ticketing"

urlpatterns = [
    path("ticketing/", views.index, name="index"),
    path("ticketing/<slug:slug>/connect/", views.connect, name="connect"),
]
