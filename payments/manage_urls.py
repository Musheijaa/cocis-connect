from django.urls import path

from . import manage_views as views

app_name = "payments_manage"

urlpatterns = [
    path("payments/donations/", views.donations, name="donations"),
    path("payments/exports/payments.csv", views.export_payments, name="export_payments"),
    path("payments/exports/donations.csv", views.export_donations, name="export_donations"),
    path(
        "payments/donations/<str:reference>/received/",
        views.donation_received,
        name="donation_received",
    ),
]
