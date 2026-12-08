from __future__ import annotations

from typing import Any

from django import forms
from django.forms import modelformset_factory

from core.forms import ConsentFormMixin
from core.models import SiteSettings
from events.forms import DateTimeLocalInput

from .models import AwardCategory, Nominee, PitchSlot, Project


def programme_choices() -> list[tuple[str, str]]:
    return [(p, p) for p in SiteSettings.load().programme_list]


class ProjectForm(ConsentFormMixin, forms.ModelForm):
    """CW-08: a student submits a Fair project. Organisers accept it before it's public."""

    class Meta:
        model = Project
        fields = [
            "title",
            "team_name",
            "members",
            "programme",
            "summary",
            "image",
            "image_alt",
            "demo_url",
            "repo_url",
        ]
        widgets = {
            "members": forms.Textarea(attrs={"rows": 4}),
            "summary": forms.Textarea(attrs={"rows": 5}),
        }

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["programme"] = forms.ChoiceField(
            choices=[("", "Choose…"), *programme_choices()]
        )
        self.fields["image"].widget.attrs["accept"] = "image/jpeg,image/png,image/webp,image/gif"
        self.fields["image"].help_text = "Optional. A screenshot or team photo, under 5 MB."


class ProjectFilterForm(forms.Form):
    programme = forms.ChoiceField(required=False)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["programme"].choices = [("", "All programmes"), *programme_choices()]


class PitchSlotForm(forms.ModelForm):
    class Meta:
        model = PitchSlot
        fields = ["starts_at", "room", "project"]
        widgets = {"starts_at": DateTimeLocalInput()}


PitchSlotFormSet = modelformset_factory(PitchSlot, form=PitchSlotForm, extra=2, can_delete=True)


AwardCategoryFormSet = modelformset_factory(
    AwardCategory,
    fields=["name", "description", "order", "nominees_published"],
    widgets={"description": forms.Textarea(attrs={"rows": 2})},
    extra=1,
    can_delete=True,
)


NomineeFormSet = modelformset_factory(
    Nominee,
    fields=["name", "project", "citation", "is_winner"],
    widgets={"citation": forms.Textarea(attrs={"rows": 2})},
    extra=2,
    can_delete=True,
)
