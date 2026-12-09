from __future__ import annotations

from typing import Any
from zoneinfo import ZoneInfo

from django import forms

from core.forms import ConsentFormMixin

from .models import TicketType

EAT = ZoneInfo("Africa/Kampala")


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
            if tt.admits == 2:
                self.fields[f"holder_{i}"].label = (
                    f"Ticket {i + 1} ({tt.name}): first person's name"
                )
                self.fields[f"guest_{i}"] = forms.CharField(
                    label=f"Ticket {i + 1} ({tt.name}): second person's name",
                    max_length=150,
                    help_text="Both names go on the ticket; one QR code lets you both in.",
                )
            if tt.requires_reg_number:
                self.fields[f"reg_{i}"] = forms.CharField(
                    label=f"Ticket {i + 1}: registration number",
                    max_length=30,
                    help_text="Must match the class list.",
                )
        self.deposit_ugx = sum(tt.installment_deposit_ugx or 0 for tt in slots)
        self.balance_due_at = min(
            (tt.balance_due_at for tt in slots if tt.balance_due_at), default=None
        )
        self.offers_installments = bool(slots) and all(tt.allows_installments for tt in slots)
        if self.offers_installments:
            from core.templatetags.ugx import format_ugx

            total = sum(tt.price_ugx for tt in slots)
            due = self.balance_due_at.astimezone(EAT).strftime("%-d %B %Y")
            self.fields["payment_plan"] = forms.ChoiceField(
                label="How do you want to pay?",
                choices=[
                    ("full", f"Pay in full: {format_ugx(total)}"),
                    (
                        "installments",
                        f"Pay in installments: {format_ugx(self.deposit_ugx)} deposit holds your "
                        f"place, the rest by {due}",
                    ),
                ],
                initial="full",
                widget=forms.RadioSelect,
            )
        self.fields["consent"] = self.fields.pop("consent")

    @property
    def installments(self) -> bool:
        return self.offers_installments and self.cleaned_data.get("payment_plan") == "installments"


class TicketTypeForm(forms.ModelForm):
    """Treasurer only (PLAN.md decision): ticket prices are money."""

    class Meta:
        model = TicketType
        fields = [
            "name",
            "description",
            "price_ugx",
            "quantity_total",
            "sales_start",
            "sales_end",
            "max_per_order",
            "requires_reg_number",
            "counts_toward_contribution",
            "admits",
            "installment_deposit_ugx",
            "balance_due_at",
        ]
        help_texts = {
            "price_ugx": "Whole Uganda shillings, e.g. 50000. Use 0 for a free ticket.",
            "sales_end": "Must be no later than the end of the event.",
        }

    def __init__(self, *args: Any, event, **kwargs: Any) -> None:
        from events.forms import DateTimeLocalInput

        self.event = event
        super().__init__(*args, **kwargs)
        for name in ("sales_start", "sales_end", "balance_due_at"):
            self.fields[name].widget = DateTimeLocalInput()
        self.fields["max_per_order"].min_value = 1

    def clean(self) -> dict[str, Any]:
        data = super().clean()
        start, end = data.get("sales_start"), data.get("sales_end")
        if start and end and end <= start:
            self.add_error("sales_end", "Sales must end after they start.")
        if end and end > self.event.ends_at:
            self.add_error("sales_end", "Sales can't continue after the event ends.")
        quantity = data.get("quantity_total")
        if quantity is not None and self.instance.pk:
            taken = self.instance.held_or_sold()
            if quantity < taken:
                self.add_error(
                    "quantity_total",
                    f"{taken} are already sold or held; the total can't go below that.",
                )
        deposit, due, price = (
            data.get("installment_deposit_ugx"),
            data.get("balance_due_at"),
            data.get("price_ugx") or 0,
        )
        if deposit is not None:
            if not 0 < deposit < price:
                self.add_error(
                    "installment_deposit_ugx",
                    "The deposit must be more than 0 and below the price.",
                )
            if due is None:
                self.add_error("balance_due_at", "Set when the balance must be paid.")
        if due and deposit is None:
            self.add_error("installment_deposit_ugx", "Set the deposit, or clear the balance date.")
        if due and due > self.event.starts_at:
            self.add_error("balance_due_at", "The balance must be due before the event starts.")
        if data.get("max_per_order") == 0:
            self.add_error("max_per_order", "Allow at least 1 per order.")
        return data
