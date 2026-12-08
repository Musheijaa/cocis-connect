from django.urls import path

from . import manage_views as views

app_name = "events_manage"

urlpatterns = [
    path("events/", views.event_list, name="list"),
    path("events/new/", views.event_create, name="create"),
    path("events/<slug:slug>/edit/", views.event_edit, name="edit"),
    path("events/<slug:slug>/submit/", views.event_submit, name="submit"),
    path("events/<slug:slug>/withdraw/", views.event_withdraw, name="withdraw"),
    path("events/<slug:slug>/cancel/", views.event_cancel, name="cancel"),
    path("events/<slug:slug>/approve/", views.event_approve, name="approve"),
    path("events/<slug:slug>/reject/", views.event_reject, name="reject"),
    path("approvals/", views.approvals, name="approvals"),
]
