from __future__ import annotations

from django import forms
from django.forms import inlineformset_factory

from events.models import Event

from .models import ElectionInfo, ElectionPosition


class ElectionInfoForm(forms.ModelForm):
    class Meta:
        model = ElectionInfo
        fields = ["who_can_vote", "how_to_vote", "commission_contact", "results_url"]
        widgets = {
            "who_can_vote": forms.Textarea(attrs={"rows": 2}),
            "how_to_vote": forms.Textarea(attrs={"rows": 4}),
        }


PositionFormSet = inlineformset_factory(
    Event,
    ElectionPosition,
    fields=["title", "candidate_names", "order"],
    extra=3,
    can_delete=True,
    widgets={"candidate_names": forms.Textarea(attrs={"rows": 3})},
)
