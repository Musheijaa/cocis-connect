"""Production settings. `python manage.py check --deploy --settings=config.settings.prod` must pass."""

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F401,F403
from .base import env

DEBUG = False
SECRET_KEY = env("SECRET_KEY")  # required: no default in production
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=[])
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

# Railway: its generated web address is trusted automatically, and its health checker (which
# calls /healthz/ over plain HTTP from inside Railway) is let in.
RAILWAY_PUBLIC_DOMAIN = env("RAILWAY_PUBLIC_DOMAIN", default="")
if RAILWAY_PUBLIC_DOMAIN:
    ALLOWED_HOSTS.append(RAILWAY_PUBLIC_DOMAIN)
    CSRF_TRUSTED_ORIGINS.append(f"https://{RAILWAY_PUBLIC_DOMAIN}")
    if not env("SITE_URL", default=""):
        SITE_URL = f"https://{RAILWAY_PUBLIC_DOMAIN}"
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
