from django.urls import path

from . import finance_views as views

app_name = "finance"

urlpatterns = [
    path("", views.index, name="index"),
    path("approvals/", views.approvals, name="approvals"),
    path("payments/<int:pk>/approve/", views.approve, name="approve"),
    path("payments/<int:pk>/reverse/", views.reverse_payment, name="reverse"),
    path("<slug:series>/", views.dashboard, name="dashboard"),
    path("<slug:series>/payments/", views.payments, name="payments"),
    path("<slug:series>/payments/new/", views.record, name="record"),
    path("<slug:series>/instalments/", views.instalments, name="instalments"),
    path("<slug:series>/sponsorships/", views.sponsorships, name="sponsorships"),
    path("<slug:series>/export/<str:kind>.csv", views.export, name="export"),
]
