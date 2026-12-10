"""Treasurer forms (docs/TREASURER_PLAN.md). Amounts are whole UGX."""

from __future__ import annotations

from typing import Any

from django import forms
from django.utils import timezone

from tickets.models import Order

from .models import Donation, OfflinePayment


class OfflinePaymentForm(forms.Form):
    FOR = (
        ("order", "A ticket order"),
        ("donation", "A donation"),
        ("sponsorship", "A sponsorship"),
    )

    paid_for = forms.ChoiceField(
        choices=FOR, widget=forms.RadioSelect, initial="order", label="Payment for"
    )
    order_ref = forms.CharField(label="Order reference", required=False, max_length=20)
    donation_ref = forms.CharField(label="Donation reference", required=False, max_length=20)
    sponsorship = forms.ModelChoiceField(queryset=None, required=False)
    amount_ugx = forms.IntegerField(label="Amount (UGX)", min_value=1, max_value=10_000_000_000)
    method = forms.ChoiceField(choices=OfflinePayment.Method.choices)
    reference = forms.CharField(
        label="Receipt / transaction reference", required=False, max_length=100
    )
    received_on = forms.DateField(
        label="Date received", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )
    note = forms.CharField(required=False, max_length=255)

    def __init__(self, *args: Any, series: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        from sponsors.models import Sponsorship

        self.series = series
        self.fields["sponsorship"].queryset = (
            Sponsorship.objects.filter(series=series)
            .exclude(status=Sponsorship.Status.CANCELLED)
            .select_related("sponsor", "tier")
        )
        self.fields["received_on"].initial = timezone.localdate()
        self.fields["amount_ugx"].widget.attrs.update({"inputmode": "numeric", "step": 1})

    def clean_received_on(self):
        day = self.cleaned_data["received_on"]
        if day > timezone.localdate():
            raise forms.ValidationError("The date received can't be in the future.")
        return day

    def clean(self) -> dict[str, Any]:
        data = super().clean()
        kind = data.get("paid_for")
        data["order"] = data["donation"] = None
        if kind == "order":
            ref = (data.get("order_ref") or "").strip().upper()
            order = Order.objects.filter(reference=ref, event__series=self.series).first()
            if order is None:
                self.add_error("order_ref", "No order with that reference in this series.")
            data["order"] = order
            data["sponsorship"] = None
        elif kind == "donation":
            ref = (data.get("donation_ref") or "").strip().upper()
            donation = Donation.objects.filter(reference=ref, series=self.series).first()
            if donation is None:
                self.add_error("donation_ref", "No donation with that reference in this series.")
            data["donation"] = donation
            data["sponsorship"] = None
        elif kind == "sponsorship" and not data.get("sponsorship"):
            self.add_error("sponsorship", "Choose the sponsorship.")
        return data


class ReasonForm(forms.Form):
    reason = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3}),
        max_length=500,
        help_text="Why this payment is being corrected. Kept in the audit log.",
    )


class DoorPaymentForm(forms.Form):
    amount_ugx = forms.IntegerField(label="Amount (UGX)", min_value=1, max_value=10_000_000_000)
    method = forms.ChoiceField(choices=OfflinePayment.Method.choices, initial="cash")
    reference = forms.CharField(label="Receipt / reference", required=False, max_length=100)
