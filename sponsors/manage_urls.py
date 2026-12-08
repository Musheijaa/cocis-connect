from django.urls import path

from . import manage_views as views

app_name = "sponsors_manage"

urlpatterns = [
    path("sponsors/", views.sponsorship_list, name="list"),
    path("sponsors/sponsorships/new/", views.sponsorship_create, name="sponsorship_create"),
    path("sponsors/sponsorships/<int:pk>/", views.sponsorship_edit, name="sponsorship_edit"),
    path("sponsors/companies/new/", views.sponsor_create, name="sponsor_create"),
    path("sponsors/companies/<slug:slug>/", views.sponsor_edit, name="sponsor_edit"),
    path("sponsors/enquiries/", views.enquiries, name="enquiries"),
    path("sponsors/enquiries/<int:pk>/toggle/", views.enquiry_toggle, name="enquiry_toggle"),
]
