from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "CoCIS Connect – Super-admin"
admin.site.site_title = "CoCIS Connect admin"


def _admin_login(request):
    """The Django admin's own sign-in has no rate limit: use the site's (accounts.views)."""
    from django.contrib.auth.views import redirect_to_login

    return redirect_to_login(request.GET.get("next", "/admin/"), "accounts:login")


urlpatterns = [
    path("admin/login/", _admin_login),
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("", include("payments.urls")),
    path("events/", include("events.urls")),
    path("manage/", include("events.manage_urls")),
    path("manage/", include("programme.manage_urls")),
    path("manage/", include("sponsors.manage_urls")),
    path("manage/", include("ticketing.manage_urls")),
    path("api/", include("ticketing.urls")),
    path("manage/", include("payments.manage_urls")),
    path("manage/finance/", include("payments.finance_urls")),
    path("manage/", include("football.manage_urls")),
    path("football/", include("football.urls")),
    path("manage/", include("elections.manage_urls")),
    path("decides/", include("elections.urls")),
    path("partners/", include("sponsors.urls")),
    path("archive/", include("archive.urls")),
    path("hub/", include("hub.urls")),
    path("manage/", include("hub.manage_urls")),
    path("manage/", include("archive.manage_urls")),
    path("", include("core.urls")),
    # Catch-all series routes (/<series-slug>/...) must stay last.
    path("", include("programme.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
elif not settings.USE_S3:
    # Uploads kept on the server's own disk (a Railway volume) are served by the site itself.
    # With USE_S3 they come straight from the bucket instead. First, before the catch-all routes.
    from django.urls import re_path

    from core.views import media

    urlpatterns.insert(0, re_path(r"^media/(?P<path>.+)$", media, name="media"))

handler403 = "core.views.forbidden"
handler404 = "core.views.not_found"
