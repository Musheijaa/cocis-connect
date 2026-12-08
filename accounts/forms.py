from __future__ import annotations

from typing import Any

from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordResetForm, UserCreationForm
from django.template.loader import render_to_string

from core.emails import queue_raw
from core.forms import ConsentFormMixin
from core.models import SiteSettings

from .models import User


class EmailAuthenticationForm(AuthenticationForm):
    username = forms.EmailField(
        label="Email", widget=forms.EmailInput(attrs={"autofocus": True, "autocomplete": "email"})
    )

    def clean_username(self) -> str:
        return self.cleaned_data["username"].strip().lower()


class SignupForm(ConsentFormMixin, UserCreationForm):
    """Self sign-up gives the Student role (a plain signed-in user). Collects only what the
    site needs; reg. number, programme and year are optional (NFR-04)."""

    class Meta:
        model = User
        fields = ("full_name", "email", "reg_number", "programme", "year")
        help_texts = {
            "reg_number": "Optional. Needed later for Finalist tickets and project submissions.",
        }

    def clean_email(self) -> str:
        email = self.cleaned_data["email"].strip().lower()
        domain = SiteSettings.load().signup_email_domain.strip().lower().lstrip("@")
        if domain and not email.endswith("@" + domain):
            raise forms.ValidationError(f"Use your @{domain} email address.")
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["year"].widget.attrs.update({"min": 1, "max": 6})


class OutboxPasswordResetForm(PasswordResetForm):
    """Send reset emails through the outbox so they are retried (NFR-06)."""

    def send_mail(
        self,
        subject_template_name: str,
        email_template_name: str,
        context: dict[str, Any],
        from_email: str | None,
        to_email: str,
        html_email_template_name: str | None = None,
    ) -> None:
        context = {**context, "site_name": SiteSettings.load().site_name}
        subject = "".join(render_to_string(subject_template_name, context).splitlines())
        body = render_to_string(email_template_name, context)
        queue_raw(to_email, subject, body)
