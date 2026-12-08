"""FR-15 page views: a per-day counter per object. Counts GET page loads by visitors; skips
obvious bots, HTMX fragments and committee previews. Stores no personal data."""

from __future__ import annotations

from datetime import date

from django.db import IntegrityError, transaction
from django.db.models import F, Model, Sum
from django.http import HttpRequest
from django.utils import timezone

from .models import PageView

BOT_MARKERS = ("bot", "crawl", "spider", "slurp", "facebookexternalhit", "preview")


def object_type(obj: Model) -> str:
    return obj._meta.label_lower


def _countable(request: HttpRequest) -> bool:
    if request.method != "GET" or request.headers.get("HX-Request"):
        return False
    agent = request.headers.get("User-Agent", "").lower()
    return not any(marker in agent for marker in BOT_MARKERS)


def record_view(request: HttpRequest, obj: Model) -> None:
    if not _countable(request):
        return
    key = {"object_type": object_type(obj), "object_id": obj.pk, "date": timezone.localdate()}
    if PageView.objects.filter(**key).update(count=F("count") + 1):
        return
    try:
        with transaction.atomic():
            PageView.objects.create(**key, count=1)
    except IntegrityError:  # another request created today's row first
        PageView.objects.filter(**key).update(count=F("count") + 1)


def views_for(objs: list[Model], since: date | None = None) -> int:
    total = 0
    for obj in objs:
        qs = PageView.objects.filter(object_type=object_type(obj), object_id=obj.pk)
        if since:
            qs = qs.filter(date__gte=since)
        total += qs.aggregate(n=Sum("count"))["n"] or 0
    return total
