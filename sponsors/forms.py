from __future__ import annotations

from typing import Any

from django import forms
from django.forms import modelformset_factory

from core.forms import ConsentFormMixin
from events.models import Event, EventSeries

from .models import Exhibitor, Sponsor, SponsorEnquiry, Sponsorship, SponsorTier


class SponsorEnquiryForm(ConsentFormMixin, forms.ModelForm):
    # Honeypot: real people never see or fill this field.
    website = forms.CharField(required=False, widget=forms.HiddenInput, label="Leave empty")

    class Meta:
        model = SponsorEnquiry
        fields = ["kind", "company", "contact_name", "email", "phone", "tier_interest", "message"]
        widgets = {
            "kind": forms.RadioSelect,
            "message": forms.Textarea(attrs={"rows": 4}),
        }
        labels = {"kind": "I'd like to", "company": "Company or organisation"}

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["tier_interest"].queryset = SponsorTier.objects.all()
        self.fields["tier_interest"].empty_label = "Not sure yet"
        self.fields["phone"].help_text = "Optional."

    def clean_website(self) -> str:
        if self.cleaned_data.get("website"):
            raise forms.ValidationError("Please leave this field empty.")
        return ""


class SponsorForm(forms.ModelForm):
    class Meta:
        model = Sponsor
        fields = [
            "name",
            "logo",
            "website",
            "about",
            "jobs_url",
            "contact_name",
            "contact_email",
            "phone",
            "is_sample",
        ]
        widgets = {"about": forms.Textarea(attrs={"rows": 4})}
        help_texts = {"logo": "PNG or WebP with a transparent background works best. Under 5 MB."}


class SponsorshipForm(forms.ModelForm):
    class Meta:
        model = Sponsorship
        fields = [
            "sponsor",
            "series",
            "tier",
            "status",
            "amount_ugx",
            "in_kind_description",
            "allocated_to",
            "events",
        ]
        widgets = {
            "events": forms.CheckboxSelectMultiple,
            "in_kind_description": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["series"].queryset = EventSeries.objects.exclude(
            kind=EventSeries.Kind.ELECTIONS
        )
        events = (
            Event.objects.filter(series__isnull=False)
            .exclude(series__kind=EventSeries.Kind.ELECTIONS)
            .select_related("series")
        )
        self.fields["events"].queryset = events
        self.fields["allocated_to"].queryset = events

    def clean(self) -> dict[str, Any]:
        cleaned = super().clean()
        series, chosen = cleaned.get("series"), cleaned.get("events")
        if series and chosen and any(e.series_id != series.pk for e in chosen):
            self.add_error("events", "Choose events in this series.")
        return cleaned


ExhibitorFormSet = modelformset_factory(
    Exhibitor,
    fields=["company_name", "booth", "roles_offered", "website", "sponsor"],
    widgets={"roles_offered": forms.Textarea(attrs={"rows": 2})},
    extra=2,
    can_delete=True,
)
