from django.urls import path

from . import views

app_name = "sponsors"

urlpatterns = [
    path("", views.partners, name="partners"),
    path("enquire/", views.enquire, name="enquire"),
    path("<slug:slug>/", views.profile, name="profile"),
]
