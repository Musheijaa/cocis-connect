from __future__ import annotations

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth import views as auth_views
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.decorators import method_decorator
from django_ratelimit.decorators import ratelimit

from .forms import EmailAuthenticationForm, SignupForm


@method_decorator(ratelimit(key="ip", rate="10/m", method="POST", block=True), name="post")
@method_decorator(
    ratelimit(key="post:username", rate="20/h", method="POST", block=True), name="post"
)
class LoginView(auth_views.LoginView):
    form_class = EmailAuthenticationForm
    template_name = "accounts/login.html"
    redirect_authenticated_user = True

    def get_default_redirect_url(self) -> str:
        """Committee members (Super-admin, Treasurer, Organiser, Approver, Election Officer)
        land on their dashboard; students and visitors on the home page. A ?next= wins."""
        from .roles import is_committee

        if is_committee(self.request.user):
            return reverse("core:manage")
        return super().get_default_redirect_url()


@ratelimit(key="ip", rate="5/h", method="POST", block=True)
def signup(request: HttpRequest) -> HttpResponse:
    if request.user.is_authenticated:
        return redirect("core:home")
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(request, "Welcome! Your student account is ready.")
        return redirect("core:home")
    return render(request, "accounts/signup.html", {"form": form})


password_reset = method_decorator(
    ratelimit(key="ip", rate="5/h", method="POST", block=True), name="post"
)(auth_views.PasswordResetView)
