"""Production settings. `python manage.py check --deploy --settings=config.settings.prod` must pass."""

from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F401,F403
from .base import env

DEBUG = False
SECRET_KEY = env("SECRET_KEY")  # required: no default in production
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=[])
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

# The site's own addresses are trusted automatically: Railway's generated domain, the public
# address (SITE_URL) and the admin's own address (ADMIN_SITE_URL), so moving to a custom domain
# only needs SITE_URL and ADMIN_SITE_URL. Railway's health checker (plain HTTP from inside
# Railway) is let in too.
for _url in (
    f"https://{env('RAILWAY_PUBLIC_DOMAIN', default='')}",
    SITE_URL,  # noqa: F405
    ADMIN_SITE_URL,  # noqa: F405
):
    _host = urlsplit(_url).hostname
    if _host and _host not in ALLOWED_HOSTS and _host not in ("localhost", "127.0.0.1"):
        ALLOWED_HOSTS.append(_host)
        CSRF_TRUSTED_ORIGINS.append(f"https://{_host}")
# www.<public host> is let in only to be redirected to the public address
# (core.middleware.WwwRedirectMiddleware).
_site_host = urlsplit(SITE_URL).hostname or ""  # noqa: F405
if _site_host.count(".") == 1 and f"www.{_site_host}" not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(f"www.{_site_host}")
if env("RAILWAY_ENVIRONMENT_NAME", default=""):
    ALLOWED_HOSTS.append("healthcheck.railway.app")
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured("Set ALLOWED_HOSTS (or deploy on Railway with a public domain).")
SECURE_REDIRECT_EXEMPT = [r"^healthz/$"]

SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=60 * 60 * 24 * 365)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = False

STORAGES["staticfiles"] = {  # noqa: F405
    "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
}

# HSTS preload is a one-way commitment for the whole domain; decide once the final web address
# is known (see docs/HANDOVER.md), then set SECURE_HSTS_PRELOAD = True and remove this line.
SILENCED_SYSTEM_CHECKS = ["security.W021"]
