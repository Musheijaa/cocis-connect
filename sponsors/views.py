from __future__ import annotations

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

from core.sharing import og_context

from .models import Sponsor


def partners(request: HttpRequest) -> HttpResponse:
    """FR-10. Tiers, logo placement and the enquiry form arrive in milestone 4."""
    return render(
        request,
        "sponsors/partners.html",
        {
            "sponsors": Sponsor.objects.all(),
            **og_context(
                "Partners", "The companies and organisations behind CoCIS student events."
            ),
        },
    )
