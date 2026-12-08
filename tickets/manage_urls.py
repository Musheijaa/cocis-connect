from django.urls import path

from . import manage_views as views

app_name = "tickets_manage"

urlpatterns = [
    path("checkin/<slug:slug>/", views.checkin, name="checkin"),
    path("ticket-types/", views.ticket_types, name="ticket_types"),
    path("ticket-types/new/<slug:slug>/", views.ticket_type_new, name="ticket_type_new"),
    path("ticket-types/<int:pk>/", views.ticket_type_edit, name="ticket_type_edit"),
    path("ticket-types/<int:pk>/delete/", views.ticket_type_delete, name="ticket_type_delete"),
]
