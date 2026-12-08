from __future__ import annotations

from typing import Any

from django import forms

from core.forms import ConsentFormMixin

from .models import TicketType


class QuantityForm(forms.Form):
    """Step 1: how many of each ticket type."""

    def __init__(self, *args: Any, ticket_types: list[TicketType], **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.ticket_types = ticket_types
        for tt in ticket_types:
            remaining = tt.remaining()
            limit = tt.max_per_order if remaining is None else min(tt.max_per_order, remaining)
            self.fields[f"qty_{tt.pk}"] = forms.IntegerField(
                label=tt.name,
                min_value=0,
                max_value=limit,
                initial=0,
                required=False,
                widget=forms.NumberInput(attrs={"inputmode": "numeric", "class": "max-w-24"}),
            )

    def clean(self) -> dict[str, Any]:
        cleaned = super().clean()
        if not any(cleaned.get(f"qty_{tt.pk}") for tt in self.ticket_types):
            raise forms.ValidationError("Choose at least one ticket.")
        return cleaned

    def rows(self) -> list[tuple[TicketType, forms.BoundField]]:
        return [(tt, self[f"qty_{tt.pk}"]) for tt in self.ticket_types]

    def quantities(self) -> dict[int, int]:
        return {tt.pk: self.cleaned_data.get(f"qty_{tt.pk}") or 0 for tt in self.ticket_types}


class CheckoutForm(ConsentFormMixin, forms.Form):
    """Step 2: buyer details and one holder name per ticket (reg. number where required)."""

    buyer_name = forms.CharField(label="Your name", max_length=150)
    email = forms.EmailField(help_text="We email the tickets here.")
    phone = forms.CharField(
        max_length=30,
        help_text="For Mobile Money and urgent event updates.",
        widget=forms.TextInput(attrs={"inputmode": "tel", "autocomplete": "tel"}),
    )

    def __init__(self, *args: Any, slots: list[TicketType], **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.slots = slots
        for i, tt in enumerate(slots):
            self.fields[f"holder_{i}"] = forms.CharField(
                label=f"Ticket {i + 1} ({tt.name}): holder's name", max_length=150
            )
            if tt.requires_reg_number:
                self.fields[f"reg_{i}"] = forms.CharField(
                    label=f"Ticket {i + 1}: registration number",
                    max_length=30,
                    help_text="Must match the class list.",
                )
        self.fields["consent"] = self.fields.pop("consent")
