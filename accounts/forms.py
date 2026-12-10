from __future__ import annotations

from typing import Any

from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordResetForm
from django.template.loader import render_to_string

from core.emails import queue_raw
from core.models import SiteSettings


class EmailAuthenticationForm(AuthenticationForm):
    username = forms.EmailField(
        label="Email", widget=forms.EmailInput(attrs={"autofocus": True, "autocomplete": "email"})
    )
    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": (
            "That email and password don't match. Passwords are case-sensitive, so check Caps "
            'Lock. If your browser filled in the password, it may be an old one: tick "Show '
            'password" to check it, or type it yourself.'
        ),
    }

    def clean_username(self) -> str:
        return self.cleaned_data["username"].strip().lower()

    def clean(self) -> dict[str, Any]:
        """Spaces copied before or after a password are the commonest sign-in failure: if the
        password as typed doesn't match, try it once more without them."""
        password = self.cleaned_data.get("password") or ""
        if password != password.strip():
            try:
                return super().clean()
            except forms.ValidationError:
                self.cleaned_data["password"] = password.strip()
        return super().clean()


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
