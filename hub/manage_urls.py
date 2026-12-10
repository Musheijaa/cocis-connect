from django.urls import path

from . import manage_views as views

app_name = "hub_manage"

urlpatterns = [
    path("hub/", views.post_list, name="list"),
    path("hub/new/", views.create, name="create"),
    path("hub/<int:pk>/edit/", views.edit, name="edit"),
    path("hub/<int:pk>/delete/", views.delete, name="delete"),
    path("hub/<int:pk>/publish/", views.toggle_publish, name="toggle_publish"),
    path("hub/<int:pk>/feature/", views.toggle_feature, name="toggle_feature"),
    path("hub/<int:pk>/duplicate/", views.duplicate, name="duplicate"),
    path("hub/bulk/", views.bulk, name="bulk"),
]
