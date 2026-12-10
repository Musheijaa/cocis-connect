from django.urls import path

from . import views

app_name = "ticketing"

urlpatterns = [
    path("ticketing/", views.index, name="index"),
    path("ticketing/<slug:slug>/", views.sales, name="sales"),
    path("ticketing/<slug:slug>/connect/", views.connect, name="connect"),
    path("ticketing/<slug:slug>/export/", views.export, name="export"),
]
