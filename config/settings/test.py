"""Test settings. Tests run on PostgreSQL so row locking (select_for_update) is real."""

from .base import *  # noqa: F401,F403
from .base import BASE_DIR

DEBUG = False
SECRET_KEY = "test-secret-key"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
SILENCED_SYSTEM_CHECKS = ["django_ratelimit.E003", "django_ratelimit.W001"]
WHITENOISE_AUTOREFRESH = True  # no collectstatic needed in tests
MEDIA_ROOT = BASE_DIR / ".pytest_cache" / "media"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
# Tests never pick up a real badge dropped into local/brand/.
BRAND_LOGO_FILE = str(BASE_DIR / ".pytest_cache" / "no-badge.png")
LOCAL_PHOTOS_DIR = str(BASE_DIR / ".pytest_cache" / "no-photos")
# Fastest WebP encoding: tests check that renditions exist, not how small they are.
WEBP_METHOD = 0

ADMIN_SITE_URL = ""  # one address in tests unless a test sets it
# Fixed here so tests never depend on a local .env (CI has none).
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver", "admin.localhost"]
