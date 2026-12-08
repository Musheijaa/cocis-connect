from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "CoCIS Events Hub – Super-admin"
admin.site.site_title = "CoCIS Events Hub admin"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("", include("tickets.urls")),
    path("", include("payments.urls")),
    path("events/", include("events.urls")),
    path("manage/", include("events.manage_urls")),
    path("manage/", include("programme.manage_urls")),
    path("manage/", include("sponsors.manage_urls")),
    path("manage/", include("tickets.manage_urls")),
    path("manage/", include("payments.manage_urls")),
    path("manage/", include("football.manage_urls")),
    path("football/", include("football.urls")),
    path("manage/", include("elections.manage_urls")),
    path("decides/", include("elections.urls")),
    path("partners/", include("sponsors.urls")),
    path("archive/", include("archive.urls")),
    path("manage/", include("archive.manage_urls")),
    path("", include("core.urls")),
    # Catch-all series routes (/<series-slug>/...) must stay last.
    path("", include("programme.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

handler403 = "core.views.forbidden"
handler404 = "core.views.not_found"
