from django.urls import path

from . import views

app_name = "elections_manage"

urlpatterns = [
    path("events/<slug:slug>/election/", views.edit_details, name="details"),
]
