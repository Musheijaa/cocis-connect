from django.urls import path

from . import views

app_name = "tickets"

urlpatterns = [
    path("events/<slug:slug>/tickets/", views.buy, name="buy"),
    path("orders/<str:reference>/<str:token>/", views.order_page, name="order"),
    path("orders/<str:reference>/<str:token>/check/", views.order_recheck, name="order_recheck"),
    path("tickets/<str:code>/", views.ticket_page, name="ticket"),
    path("tickets/<str:code>/ticket.pdf", views.ticket_pdf, name="ticket_pdf"),
]
