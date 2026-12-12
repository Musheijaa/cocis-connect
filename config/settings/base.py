"""Settings shared by every environment. Environment-specific files import from here."""

from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env", overwrite=False)

SECRET_KEY = env("SECRET_KEY", default="insecure-dev-key-change-me")
DEBUG = env.bool("DEBUG", default=False)
ALLOWED_HOSTS: list[str] = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
# On Railway the public address defaults to the service's own domain. Worked out here, before
# the security policy below lists the site's addresses.
_RAILWAY_DOMAIN = env("RAILWAY_PUBLIC_DOMAIN", default="")
SITE_URL: str = env(
    "SITE_URL", default=f"https://{_RAILWAY_DOMAIN}" if _RAILWAY_DOMAIN else "http://localhost:8000"
).rstrip("/")
# The admin's own address (e.g. https://admin.example.org). Empty: the admin stays at
# SITE_URL/manage/. In production its host is trusted automatically; in development add it to
# ALLOWED_HOSTS (core.middleware.AdminHostMiddleware).
ADMIN_SITE_URL: str = env("ADMIN_SITE_URL", default="").rstrip("/")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "whitenoise.runserver_nostatic",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    # Project apps
    "core",
    "accounts",
    "events",
    "programme",
    "sponsors",
    "tickets",
    "ticketing",
    "hub",
    "payments",
    "football",
    "elections",
    "archive",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "core.middleware.AdminHostMiddleware",
    "core.middleware.SecurityHeadersMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "core.middleware.CurrentUserMiddleware",
    "django_ratelimit.middleware.RatelimitMiddleware",  # renders RATELIMIT_VIEW (429)
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],  # project-wide overrides (Django admin styling)
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.site",
            ],
        },
    }
]

DATABASES = {
    "default": env.db("DATABASE_URL", default="postgres://cocis:cocis@localhost:5434/cocis")
}
DATABASES["default"]["ATOMIC_REQUESTS"] = False
DATABASES["default"]["CONN_MAX_AGE"] = env.int("CONN_MAX_AGE", default=60)
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "core:home"
LOGOUT_REDIRECT_URL = "core:home"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-gb"
TIME_ZONE = "Africa/Kampala"
USE_I18N = True
USE_TZ = True
USE_THOUSAND_SEPARATOR = False  # money is formatted explicitly with the |ugx filter

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

USE_S3 = env.bool("USE_S3", default=False)
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
if USE_S3:
    STORAGES["default"] = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "access_key": env("AWS_ACCESS_KEY_ID"),
            "secret_key": env("AWS_SECRET_ACCESS_KEY"),
            "bucket_name": env("AWS_STORAGE_BUCKET_NAME"),
            "endpoint_url": env("AWS_S3_ENDPOINT_URL", default=None) or None,
            "region_name": env("AWS_S3_REGION_NAME", default=None) or None,
            "default_acl": None,
            "querystring_auth": False,
            "file_overwrite": False,
        },
    }

# Data retention: the committee's financial year ends on the last day of this month (6 = June,
# Uganda's financial year). Confirm with the Treasurer. See core/retention.py.
RETENTION_FY_END_MONTH = env.int("RETENTION_FY_END_MONTH", default=6)

# Uploads: images only and under 5 MB (NFR-05); enforced by core.validators.
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = MAX_UPLOAD_BYTES + 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = MAX_UPLOAD_BYTES

# Email
vars().update(env.email_url("EMAIL_URL", default="consolemail://"))
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="CoCIS Connect <no-reply@localhost>")
SERVER_EMAIL = DEFAULT_FROM_EMAIL
EMAIL_OUTBOX_MAX_ATTEMPTS = 6
# Off: emails wait in the outbox (nothing is sent, printed or dropped) until email is set up;
# switching it on later sends what is still due.
EMAIL_ENABLED = env.bool("EMAIL_ENABLED", default=True)

# Cache: the database cache is shared between worker processes, which rate limiting needs.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "cache_table",
    }
}

RATELIMIT_VIEW = "core.views.ratelimited"
CSRF_FAILURE_VIEW = "core.views.csrf_failure"
RATELIMIT_IP_META_KEY = env("RATELIMIT_IP_META_KEY", default=None) or None

# Payments (milestone 5)
PAYMENT_PROVIDER = env("PAYMENT_PROVIDER", default="manual")
FLW_BASE_URL = env("FLW_BASE_URL", default="https://api.flutterwave.com")
FLW_SECRET_KEY = env("FLW_SECRET_KEY", default="")
FLW_WEBHOOK_HASH = env("FLW_WEBHOOK_HASH", default="")

# Security defaults that hold everywhere; prod.py tightens further.
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = False  # HTMX reads the token from the page, not the cookie
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
# Content-Security-Policy (core.middleware.SecurityHeadersMiddleware). Extra image hosts (e.g. an
# S3 media domain) and payment-page hosts come from the environment.
_CSP_IMG = " ".join(env.list("CSP_IMG_HOSTS", default=[]))
_CSP_SITES = " ".join(u for u in {SITE_URL.rstrip("/"), ADMIN_SITE_URL} if u)
_CSP_FORM = " ".join(env.list("CSP_FORM_HOSTS", default=["https://*.flutterwave.com"]))
# Ticketing partner (ticketing app): their module is embedded on event pages, so its addresses
# are allowed to frame/script/connect. The webhook secret signs the sales they send us.
TICKETING_PARTNER_NAME: str = env("TICKETING_PARTNER_NAME", default="")
# Custospark Events API (docs: https://events.custospark.com/developers). Server-side only.
CUSTOSPARK_API_KEY: str = env("CUSTOSPARK_API_KEY", default="")
CUSTOSPARK_API_URL: str = env(
    "CUSTOSPARK_API_URL", default="https://events-api.custospark.com/api/v1"
).rstrip("/")
CUSTOSPARK_SITE_URL: str = env(
    "CUSTOSPARK_SITE_URL", default="https://events.custospark.com"
).rstrip("/")
# Applied once when the site first connects to a Custospark Dinner (ticketing/autoconnect.py):
# who pays the processing fee (user decision: the buyer), and the ticket types (flyer prices,
# UGX) to add if missing. Existing prices on Custospark are never changed.
CUSTOSPARK_FEE_BEARER: str = env("CUSTOSPARK_FEE_BEARER", default="CUSTOMER").upper()
DINNER_TICKET_TYPES: str = env(
    "DINNER_TICKET_TYPES", default="Single:120000,Couple:200000,Alumni:150000"
)
DINNER_NEW_TYPE_QUANTITY: int = env.int("DINNER_NEW_TYPE_QUANTITY", default=100)
TICKETING_EMBED_ORIGINS: list[str] = env.list("TICKETING_EMBED_ORIGINS", default=[])
TICKETING_WEBHOOK_SECRET: str = env("TICKETING_WEBHOOK_SECRET", default="")
TICKETING_WEBHOOK_TOLERANCE_SECONDS = 300
_TKT = " ".join(TICKETING_EMBED_ORIGINS)
_NONE = "'none'"
CONTENT_SECURITY_POLICY: str = "; ".join(
    [
        "default-src 'self'",
        f"script-src 'self' {_TKT}".strip(),
        "style-src 'self' 'unsafe-inline'",
        " ".join(["img-src 'self' data: blob:", _CSP_IMG, _TKT]).strip(),
        "font-src 'self'",
        f"connect-src 'self' {_TKT}".strip(),
        f"frame-src {_TKT or _NONE}",
        "media-src 'self' blob:",
        "object-src 'none'",
        "base-uri 'self'",
        # The public site and the admin address: signing in on one may continue on the other.
        f"form-action 'self' {_CSP_SITES} {_CSP_FORM} {_TKT}".strip(),
        "frame-ancestors 'none'",
    ]
)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {"django.db.backends": {"level": "WARNING"}},
}

# Official University badge for the header (never committed; see core/seed.py).
# The college's own photos (real people, never committed; see core/local_photos.py).
LOCAL_PHOTOS_DIR = env("LOCAL_PHOTOS_DIR", default=str(BASE_DIR / "local" / "photos"))
BRAND_LOGO_FILE = env("BRAND_LOGO_FILE", default=str(BASE_DIR / "local" / "brand" / "badge.png"))

# Installment reminders (Dinner): days before the balance date, plus a nudge every N days
# while the date is further away than the first window. Sent by `send_reminders`.
INSTALLMENT_REMINDER_DAYS = (14, 7, 3, 1)
INSTALLMENT_NUDGE_EVERY_DAYS = 30
