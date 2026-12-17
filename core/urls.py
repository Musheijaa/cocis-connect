from django.urls import path, re_path

from . import app_icons, seo, site_images, superadmin, views

app_name = "core"

urlpatterns = [
    path("", views.home, name="home"),
    path("about/", views.about, name="about"),
    path("contact/", views.contact, name="contact"),
    path("privacy/", views.privacy, name="privacy"),
    path("photo-credits/", views.photo_credits, name="photo_credits"),
    path("search/", views.search_page, name="search"),
    path("manage/", views.manage_dashboard, name="manage"),
    path("manage/people/", superadmin.people, name="people"),
    path("manage/people/invite/", superadmin.invite, name="invite"),
    path("manage/people/<int:pk>/", superadmin.person, name="person"),
    path("manage/people/<int:pk>/password/", superadmin.set_password, name="set_password"),
    path("manage/activity/", superadmin.activity, name="activity"),
    path("manage/emails/", superadmin.emails, name="emails"),
    path("manage/images/", site_images.index, name="images"),
    path("manage/images/<slug:key>/add/", site_images.add, name="image_add"),
    path("manage/images/<slug:key>/<int:pk>/", site_images.edit, name="image_edit"),
    path("manage/images/<slug:key>/<int:pk>/remove/", site_images.remove, name="image_remove"),
    path("manage/emails/<int:pk>/retry/", superadmin.email_retry, name="email_retry"),
    path("healthz/", views.health, name="health"),
    path("robots.txt", seo.robots_txt, name="robots"),
    path("sitemap.xml", seo.sitemap_xml, name="sitemap"),
    re_path(r"^(?P<key>[0-9a-f]{32})\.txt$", seo.indexnow_key, name="indexnow_key"),
    path("manifest.webmanifest", app_icons.manifest, name="manifest"),
    path("icons/<slug:purpose>-<int:size>.png", app_icons.icon, name="app_icon"),
]
