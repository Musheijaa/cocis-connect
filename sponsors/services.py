from __future__ import annotations

from typing import Any

from django.contrib.auth import get_user_model
from django.db import transaction

from accounts.roles import Role
from core.emails import queue_email
from core.models import SiteSettings

from .models import SponsorEnquiry


def committee_emails() -> list[str]:
    User = get_user_model()
    treasurers = User.objects.filter(groups__name=Role.TREASURER.value, is_active=True)
    return sorted({SiteSettings.load().contact_email, *treasurers.values_list("email", flat=True)})


@transaction.atomic
def record_enquiry(form: Any, series: Any = None) -> SponsorEnquiry:
    enquiry: SponsorEnquiry = form.save(commit=False)
    enquiry.series = series
    enquiry.save()
    queue_email(
        committee_emails(),
        f"New {enquiry.get_kind_display().lower()} enquiry: {enquiry.company}",
        "sponsors/emails/enquiry_committee",
        {"enquiry": enquiry},
    )
    queue_email(
        enquiry.email,
        "Thanks for your interest in CoCIS events",
        "sponsors/emails/enquiry_ack",
        {"enquiry": enquiry},
    )
    return enquiry
