from __future__ import annotations

from typing import Any

from django import forms
from django.urls import reverse_lazy
from django.utils.functional import lazy
from django.utils.html import format_html

from .models import ContactMessage


def _consent_label() -> str:
    return format_html(
        'I agree that my details are used as described in the <a href="{}">privacy notice</a>.',
        reverse_lazy("core:privacy"),
    )


class ConsentFormMixin(forms.Form):
    """Adds the required consent checkbox to every form that takes personal data (NFR-04)."""

    consent = forms.BooleanField(
        required=True,
        label=lazy(_consent_label, str)(),
        error_messages={"required": "Please confirm you agree before continuing."},
    )

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # Keep consent as the last field.
        self.fields["consent"] = self.fields.pop("consent")


class ContactForm(ConsentFormMixin, forms.ModelForm):
    # Honeypot: real people never see or fill this field.
    website = forms.CharField(required=False, widget=forms.HiddenInput, label="Leave empty")

    class Meta:
        model = ContactMessage
        fields = ["name", "email", "subject", "message"]
        labels = {"name": "Your name", "email": "Email address"}
        widgets = {"message": forms.Textarea(attrs={"rows": 6})}

    def clean_website(self) -> str:
        if self.cleaned_data.get("website"):
            raise forms.ValidationError("Please leave this field empty.")
        return ""
