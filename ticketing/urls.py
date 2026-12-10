from django.urls import path

from . import views

app_name = "ticketing_api"

urlpatterns = [
    path("ticketing/webhook/", views.webhook, name="webhook"),
    path("events/", views.events_feed, name="events"),
]
