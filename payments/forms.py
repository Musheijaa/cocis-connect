from __future__ import annotations

import csv
import io
from typing import Any

from django import forms

from core.forms import ConsentFormMixin
from core.models import SiteSettings
from core.templatetags.ugx import format_ugx

from .models import OfflinePayment


class DonationForm(ConsentFormMixin, forms.Form):
    amount = forms.ChoiceField(label="Amount", widget=forms.RadioSelect)
    custom_amount = forms.IntegerField(
        label="Other amount (UGX)",
        required=False,
        min_value=1,
        widget=forms.NumberInput(attrs={"inputmode": "numeric"}),
    )
    name = forms.CharField(
        max_length=150,
        required=False,
        help_text="Shown on the donor wall unless you give anonymously.",
    )
    email = forms.EmailField(help_text="For your receipt.")
    phone = forms.CharField(max_length=30, required=False, help_text="For Mobile Money.")
    message = forms.CharField(
        max_length=280, required=False, widget=forms.Textarea(attrs={"rows": 2})
    )
    is_anonymous = forms.BooleanField(required=False, label="Give anonymously (don't show my name)")

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        s = SiteSettings.load()
        self.minimum = s.donation_minimum_ugx
        self.fields["amount"].choices = [
            (str(a), format_ugx(a)) for a in s.donation_preset_amounts
        ] + [("other", "Other amount")]
        self.fields["custom_amount"].help_text = f"Minimum {format_ugx(self.minimum)}."
        self.fields["consent"] = self.fields.pop("consent")

    def clean(self) -> dict[str, Any]:
        cleaned = super().clean()
        choice = cleaned.get("amount")
        if choice == "other":
            amount = cleaned.get("custom_amount")
            if not amount:
                self.add_error("custom_amount", "Enter an amount.")
                return cleaned
        elif choice:
            amount = int(choice)
        else:
            return cleaned
        if amount < self.minimum:
            self.add_error("custom_amount", f"The minimum donation is {format_ugx(self.minimum)}.")
        cleaned["amount_ugx"] = amount
        if cleaned.get("is_anonymous") is False and not cleaned.get("name"):
            cleaned["is_anonymous"] = True  # no name given: nothing to show
        return cleaned


class OfflinePaymentForm(forms.Form):
    amount_ugx = forms.IntegerField(label="Amount received (UGX)", min_value=1)
    method = forms.ChoiceField(choices=OfflinePayment.Method.choices)
    note = forms.CharField(
        max_length=255, required=False, help_text="e.g. receipt number or MoMo transaction ID."
    )
    allow_oversell = forms.BooleanField(
        required=False,
        label="Issue anyway if stock has run out",
        help_text="Only for expired manual orders: confirms you accept selling past the limit.",
    )


class RosterUploadForm(forms.Form):
    """CSV with columns: full_name, reg_number, email, expected_ugx (header row required)."""

    file = forms.FileField(
        label="Class list (CSV)", help_text="Columns: full_name, reg_number, email, expected_ugx."
    )
    replace = forms.BooleanField(
        required=False, label="Replace the current list (otherwise rows are added or updated)"
    )

    REQUIRED = {"full_name", "reg_number"}

    def clean_file(self) -> list[dict[str, Any]]:
        upload = self.cleaned_data["file"]
        if upload.size > 1024 * 1024:
            raise forms.ValidationError("The file must be under 1 MB.")
        try:
            text = upload.read().decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise forms.ValidationError("Save the file as CSV (UTF-8).") from exc
        reader = csv.DictReader(io.StringIO(text))
        headers = {h.strip().lower() for h in (reader.fieldnames or [])}
        if not headers >= self.REQUIRED:
            raise forms.ValidationError("The first row must include full_name and reg_number.")
        rows, errors = [], []
        for n, raw in enumerate(reader, start=2):
            row = {k.strip().lower(): (v or "").strip() for k, v in raw.items() if k}
            if not row.get("full_name") and not row.get("reg_number"):
                continue
            if not row.get("full_name") or not row.get("reg_number"):
                errors.append(f"Row {n}: full_name and reg_number are required.")
                continue
            expected = row.get("expected_ugx", "").replace(",", "")
            if expected and not expected.isdigit():
                errors.append(f"Row {n}: expected_ugx must be a whole number.")
                continue
            rows.append(
                {
                    "full_name": row["full_name"],
                    "reg_number": row["reg_number"].replace(" ", "").upper(),
                    "email": row.get("email", ""),
                    "expected_ugx": int(expected) if expected else None,
                }
            )
        if errors:
            raise forms.ValidationError(errors[:10])
        if not rows:
            raise forms.ValidationError("The file has no rows.")
        return rows
