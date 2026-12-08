from django.urls import path

from . import views

app_name = "payments"

urlpatterns = [
    path("payments/return/<str:provider>/", views.payment_return, name="return"),
    path("payments/webhook/<str:provider>/", views.webhook, name="webhook"),
    path("donations/<str:reference>/<str:token>/", views.donation_page, name="donation"),
]
