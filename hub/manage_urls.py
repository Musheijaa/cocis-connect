from django.urls import path

from . import manage_views as views

app_name = "hub_manage"

urlpatterns = [
    path("hub/", views.post_list, name="list"),
    path("hub/new/", views.create, name="create"),
    path("hub/<int:pk>/edit/", views.edit, name="edit"),
    path("hub/<int:pk>/delete/", views.delete, name="delete"),
]
