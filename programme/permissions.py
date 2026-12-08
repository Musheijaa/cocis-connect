from __future__ import annotations

from typing import Any

from django.shortcuts import get_object_or_404

from events.models import EventSeries
from events.permissions import is_event_organiser

from .models import Project


def can_manage_fair(user: Any, series: EventSeries) -> bool:
    return series.fair_event is not None and is_event_organiser(user, series.fair_event)


def can_manage_dinner(user: Any, series: EventSeries) -> bool:
    return series.dinner_event is not None and is_event_organiser(user, series.dinner_event)


def can_view_project(user: Any, project: Project) -> bool:
    if project.status == Project.Status.ACCEPTED and project.event.is_public:
        return True
    if getattr(user, "is_authenticated", False) and project.submitted_by_id == user.pk:
        return True
    return is_event_organiser(user, project.event)


def can_edit_own_project(user: Any, project: Project) -> bool:
    """Students edit their submission until an organiser reviews it."""
    return (
        getattr(user, "is_authenticated", False)
        and project.submitted_by_id == user.pk
        and project.status == Project.Status.SUBMITTED
    )


def series_check(rule):
    def check(user: Any, series_slug: str, **_: Any) -> bool:
        return rule(user, get_object_or_404(EventSeries, slug=series_slug))

    check.__name__ = f"series_check_{rule.__name__}"
    return check
