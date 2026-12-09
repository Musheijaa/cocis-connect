from django.urls import path

from . import manage_views as views

app_name = "payments_manage"

urlpatterns = [
    path("payments/", views.dashboard, name="dashboard"),
    path("payments/orders/<str:reference>/", views.order_detail, name="order"),
    path("payments/orders/<str:reference>/refund/", views.order_refund, name="refund"),
    path("payments/notices/<int:pk>/confirm/", views.notice_confirm, name="notice_confirm"),
    path("payments/notices/<int:pk>/reject/", views.notice_reject, name="notice_reject"),
    path("payments/donations/", views.donations, name="donations"),
    path("payments/exports/payments.csv", views.export_payments, name="export_payments"),
    path("payments/exports/donations.csv", views.export_donations, name="export_donations"),
    path(
        "payments/donations/<str:reference>/received/",
        views.donation_received,
        name="donation_received",
    ),
    path("payments/contributions/<slug:slug>/", views.contribution_detail, name="contributions"),
    path(
        "payments/contributions/<slug:slug>/<int:pk>/pay/",
        views.roster_payment,
        name="roster_payment",
    ),
]
