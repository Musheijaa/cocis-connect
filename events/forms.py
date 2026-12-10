from __future__ import annotations

from typing import Any

from django import forms
from django.contrib.auth import get_user_model
from django.forms import inlineformset_factory

from accounts.roles import Role, has_role

from .models import Announcement, Event, EventSeries, ProgrammeItem

DATETIME_FORMAT = "%Y-%m-%dT%H:%M"


class DateTimeLocalInput(forms.DateTimeInput):
    input_type = "datetime-local"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(format=DATETIME_FORMAT, **kwargs)


class EventFilterForm(forms.Form):
    """Query-string filters for /events/ (FR-02). Invalid values fall back to defaults."""

    VIEW_CHOICES = [("list", "List"), ("month", "Month")]
    WHEN_CHOICES = [("upcoming", "Upcoming"), ("past", "Past")]

    view = forms.ChoiceField(choices=VIEW_CHOICES, required=False)
    type = forms.ChoiceField(
        choices=[
            ("", "All types"),
            *[c for c in Event.Type.choices if c[0] != Event.Type.ELECTIONS],
        ],
        required=False,
    )
    audience = forms.ChoiceField(
        choices=[("", "All audiences"), *Event.Audience.choices], required=False
    )
    series = forms.SlugField(required=False, widget=forms.HiddenInput)
    when = forms.ChoiceField(choices=WHEN_CHOICES, required=False, widget=forms.HiddenInput)
    month = forms.RegexField(
        regex=r"^\d{4}-(0[1-9]|1[0-2])$", required=False, widget=forms.HiddenInput
    )

    def cleaned_or_default(self) -> dict[str, str]:
        data = {
            "view": "list",
            "type": "",
            "audience": "",
            "series": "",
            "when": "upcoming",
            "month": "",
        }
        if self.is_valid():
            data.update({k: v for k, v in self.cleaned_data.items() if v})
        else:
            for name in data:
                if name not in self.errors and self.data.get(name):
                    data[name] = self.data[name]
        return data


MONEY_FIELDS = ("budget_ugx", "sponsorship_target_ugx", "contribution_target_ugx")


class EventForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = [
            "title",
            "summary",
            "type",
            "audience",
            "audience_detail",
            "series",
            "starts_at",
            "ends_at",
            "venue",
            "map_url",
            "body",
            "cover_image",
            "cover_image_alt",
            "cover_image_credit",
            "cover_image_credit_url",
            "is_paid",
            "budget_ugx",
            "sponsorship_target_ugx",
            "contribution_target_ugx",
            "order_in_series",
            "co_organisers",
        ]
        widgets = {
            "starts_at": DateTimeLocalInput(),
            "ends_at": DateTimeLocalInput(),
            "summary": forms.Textarea(attrs={"rows": 2}),
            "body": forms.Textarea(attrs={"rows": 8}),
            "co_organisers": forms.CheckboxSelectMultiple,
        }
        help_texts = {
            "starts_at": "East Africa Time (EAT).",
            "body": "Plain text. Line breaks are kept.",
            "map_url": "e.g. a Google Maps link to the venue.",
        }

    def __init__(self, *args: Any, user: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.user = user
        for name in ("starts_at", "ends_at"):
            self.fields[name].input_formats = [DATETIME_FORMAT, "%Y-%m-%d %H:%M"]
        self.fields["series"].queryset = EventSeries.objects.all()
        User = get_user_model()
        owner_id = self.instance.owner_id if self.instance.pk else user.pk
        self.fields["co_organisers"].queryset = (
            User.objects.filter(
                groups__name__in=[Role.ORGANISER.value, Role.TREASURER.value], is_active=True
            )
            .exclude(pk=owner_id)
            .distinct()
            .order_by("full_name")
        )
        self.fields["co_organisers"].help_text = "Committee members who can also manage this event."
        # Budgets and targets are money decisions: only the Treasurer sets them.
        if not has_role(user, Role.TREASURER):
            for name in MONEY_FIELDS:
                del self.fields[name]
        self.fields["cover_image"].widget.attrs[
            "accept"
        ] = "image/jpeg,image/png,image/webp,image/gif"


ProgrammeItemFormSet = inlineformset_factory(
    Event,
    ProgrammeItem,
    fields=["starts_at", "ends_at", "title", "location", "speaker"],
    widgets={"starts_at": DateTimeLocalInput(), "ends_at": DateTimeLocalInput()},
    extra=2,
    can_delete=True,
)


class ReasonForm(forms.Form):
    reason = forms.CharField(widget=forms.Textarea(attrs={"rows": 4}), max_length=2000)

    def __init__(
        self, *args: Any, required: bool = True, label: str = "Reason", **kwargs: Any
    ) -> None:
        super().__init__(*args, **kwargs)
        self.fields["reason"].required = required
        self.fields["reason"].label = label


class AnnouncementForm(forms.ModelForm):
    class Meta:
        model = Announcement
        fields = ["title", "body", "image", "image_alt", "pinned", "published_at"]
        widgets = {"published_at": DateTimeLocalInput(), "body": forms.Textarea(attrs={"rows": 4})}
        help_texts = {
            "pinned": "Pinned announcements also show on the Home page.",
            "image": "Optional. Shown in the news list; without one, the event's picture is used.",
            "published_at": "Leave as now to post straight away, or pick a later time (EAT).",
        }
