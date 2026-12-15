"""Request middleware: the current user for audit logging; www redirect; the separate admin
address."""

from __future__ import annotations

from collections.abc import Callable
from contextvars import ContextVar
from typing import Any
from urllib.parse import urlsplit

from django.conf import settings
from django.http import (
    HttpRequest,
    HttpResponse,
    HttpResponsePermanentRedirect,
    HttpResponseRedirect,
)

_current_user: ContextVar[Any] = ContextVar("current_user", default=None)


def get_current_user() -> Any:
    return _current_user.get()


class CurrentUserMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        token = _current_user.set(getattr(request, "user", None))
        try:
            return self.get_response(request)
        finally:
            _current_user.reset(token)


ADMIN_PREFIXES = ("/manage/", "/admin/")
# What the admin address may also serve: sign-in, files, and the pages Django needs.
ADMIN_ALSO = ("/accounts/", "/static/", "/media/", "/favicon.ico")


def _host(url: str) -> str:
    return urlsplit(url).netloc.lower()


class WwwRedirectMiddleware:
    """www.<public host> redirects permanently to the public address (SITE_URL), so the site has
    one address, one sign-in cookie and one set of share links."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        site_host = _host(settings.SITE_URL)
        if site_host and not site_host.startswith("www."):
            host = request.META.get("HTTP_HOST", "").lower()
            if host == f"www.{site_host}":
                return HttpResponsePermanentRedirect(settings.SITE_URL + request.get_full_path())
        return self.get_response(request)


class AdminHostMiddleware:
    """When ADMIN_SITE_URL is set, the admin (/manage/ and the Django admin) lives only at that
    address and the public site only at SITE_URL; each redirects to the other. The admin address
    opens on the overview. Sign-in cookies are per address, so the admin has its own sign-in."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        admin_url = settings.ADMIN_SITE_URL
        if not admin_url:
            return self.get_response(request)
        path = request.path
        on_admin = request.get_host().lower() == _host(admin_url)
        if on_admin:
            if path == "/":
                return HttpResponseRedirect("/manage/")
            if not path.startswith(ADMIN_PREFIXES + ADMIN_ALSO):
                return HttpResponseRedirect(settings.SITE_URL + request.get_full_path())
        elif path.startswith(ADMIN_PREFIXES):
            return HttpResponseRedirect(admin_url + request.get_full_path())
        return self.get_response(request)


class SecurityHeadersMiddleware:
    """Content-Security-Policy and Permissions-Policy on every response (NFR-05). The policy
    allows scripts from this site only (no inline code, no eval); inline styles are allowed for
    the theme colours and image focal points. The camera is allowed for check-in only."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)
        if settings.CONTENT_SECURITY_POLICY:
            response.headers.setdefault("Content-Security-Policy", settings.CONTENT_SECURITY_POLICY)
        # The ticketing partner's module may take card payments inside its frame.
        partner = " ".join(f'"{o}"' for o in getattr(settings, "TICKETING_EMBED_ORIGINS", []))
        payment = f"({partner})" if partner else "()"
        response.headers.setdefault(
            "Permissions-Policy",
            f"camera=(), microphone=(), geolocation=(), payment={payment}, usb=(), "
            "interest-cohort=()",
        )
        return response
