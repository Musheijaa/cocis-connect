from __future__ import annotations

import secrets
from urllib.parse import urlencode, urlsplit

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth import views as auth_views
from django.core import signing
from django.core.cache import cache
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django_ratelimit.decorators import ratelimit

from .forms import EmailAuthenticationForm


@method_decorator(ratelimit(key="ip", rate="10/m", method="POST", block=True), name="post")
@method_decorator(
    ratelimit(key="post:username", rate="20/h", method="POST", block=True), name="post"
)
class LoginView(auth_views.LoginView):
    form_class = EmailAuthenticationForm
    template_name = "accounts/login.html"
    redirect_authenticated_user = True

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        response = super().form_valid(form)
        handoff = admin_handoff_url(self.request, self.get_redirect_url())
        return redirect(handoff) if handoff else response

    def get_default_redirect_url(self) -> str:
        """Committee members (Super-admin, Treasurer, Organiser, Approver, Election Officer)
        land on their dashboard; students and visitors on the home page. A ?next= wins."""
        from .roles import is_committee

        if is_committee(self.request.user):
            return reverse("core:manage")
        return super().get_default_redirect_url()


@method_decorator(ratelimit(key="user", rate="10/h", method="POST", block=True), name="post")
class PasswordChangeView(auth_views.PasswordChangeView):
    """Signed-in people choose their own password; they stay signed in afterwards."""

    template_name = "accounts/password_change.html"

    def get_success_url(self) -> str:
        from .roles import is_committee

        return reverse("core:manage") if is_committee(self.request.user) else reverse("core:home")

    def form_valid(self, form):  # type: ignore[no-untyped-def]
        from core.audit import audit

        response = super().form_valid(form)
        audit(self.request.user, "user.password_changed", self.request.user)
        messages.success(self.request, "Your password has been changed.")
        return response


# --- One sign-in for both addresses -----------------------------------------------------------
# The admin (/manage/) has its own address (ADMIN_SITE_URL) and browsers keep sign-in cookies per
# address. A committee member who signs in on the public site is passed to the admin address with
# a signed link that works once, within a minute, so they don't have to sign in twice.

HANDOFF_SALT = "accounts.admin-handoff"
HANDOFF_MAX_AGE = 60


def _on_admin_host(request: HttpRequest) -> bool:
    return request.get_host().lower() == urlsplit(settings.ADMIN_SITE_URL).netloc.lower()


def admin_handoff_url(request: HttpRequest, next_url: str = "") -> str | None:
    from .roles import is_committee

    user = request.user
    if not settings.ADMIN_SITE_URL or _on_admin_host(request) or not is_committee(user):
        return None
    if next_url and not next_url.startswith(("/manage/", "/admin/")):
        return None  # they asked for a public page: stay on the public site
    nonce = secrets.token_urlsafe(16)
    cache.set(f"handoff:{nonce}", user.pk, HANDOFF_MAX_AGE)
    token = signing.dumps({"u": user.pk, "n": nonce}, salt=HANDOFF_SALT)
    query = urlencode({"t": token, "next": next_url or reverse("core:manage")})
    return f"{settings.ADMIN_SITE_URL}{reverse('accounts:handoff')}?{query}"


def handoff(request: HttpRequest) -> HttpResponse:
    """Admin address: finish the sign-in started on the public site."""
    from .models import User
    from .roles import is_committee

    if not settings.ADMIN_SITE_URL or not _on_admin_host(request):
        raise Http404
    try:
        data = signing.loads(request.GET.get("t", ""), salt=HANDOFF_SALT, max_age=HANDOFF_MAX_AGE)
    except signing.BadSignature:
        data = None
    # cache.delete returns True only for the first use: the link works once.
    if not data or not cache.delete(f"handoff:{data.get('n')}"):
        messages.error(request, "That sign-in link has expired. Please sign in again.")
        return redirect("accounts:login")
    user = User.objects.filter(pk=data.get("u"), is_active=True).first()
    if user is None or not is_committee(user):
        return redirect("accounts:login")
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    next_url = request.GET.get("next", "")
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        next_url = reverse("core:manage")
    return redirect(next_url)


password_reset = method_decorator(
    ratelimit(key="ip", rate="5/h", method="POST", block=True), name="post"
)(auth_views.PasswordResetView)
