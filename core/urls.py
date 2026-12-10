from django.urls import path

from . import superadmin, views

app_name = "core"

urlpatterns = [
    path("", views.home, name="home"),
    path("privacy/", views.privacy, name="privacy"),
    path("photo-credits/", views.photo_credits, name="photo_credits"),
    path("search/", views.search_page, name="search"),
    path("manage/", views.manage_dashboard, name="manage"),
    path("manage/people/", superadmin.people, name="people"),
    path("manage/people/invite/", superadmin.invite, name="invite"),
    path("manage/people/<int:pk>/", superadmin.person, name="person"),
    path("manage/activity/", superadmin.activity, name="activity"),
    path("manage/emails/", superadmin.emails, name="emails"),
    path("manage/images/", superadmin.images, name="images"),
    path("manage/emails/<int:pk>/retry/", superadmin.email_retry, name="email_retry"),
    path("healthz/", views.health, name="health"),
]
