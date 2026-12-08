from __future__ import annotations

from typing import Any

from django import forms
from django.urls import reverse_lazy
from django.utils.functional import lazy
from django.utils.html import format_html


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
