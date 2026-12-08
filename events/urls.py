from django.urls import path

from . import views

app_name = "events"

urlpatterns = [
    path("", views.event_calendar, name="calendar"),
    path("<slug:slug>/", views.event_detail, name="detail"),
    path("<slug:slug>/calendar.ics", views.event_ics, name="ics"),
    path("<slug:slug>/rsvp/", views.event_rsvp, name="rsvp"),
]
