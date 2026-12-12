"""Numbers for the admin overview (/manage/). Each block is built only for the roles that may
see it: the Super-admin the whole site, organisers counts for their own events only. Tickets
and money are on Custospark Events (2026-12-12), not here. Counts and totals, no personal data,
except the recent-activity list, which is for the Super-admin."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from django.db.models import Count, Sum
from django.utils import timezone

from accounts.roles import Role, has_role, is_super_admin

EAT = ZoneInfo("Africa/Kampala")


@dataclass(frozen=True)
class Day:
    day: date
    amount: int
    height: int  # bar height, 0-100 (% of the busiest day)


def _sum(qs, field: str) -> int:
    return qs.aggregate(t=Sum(field))["t"] or 0


def site_block(now: datetime) -> dict[str, Any]:
    """The Super-admin's overview: the whole site, no money (user decision)."""
    from core.models import PageView
    from events.models import RSVP, Event
    from football.models import Match, Tournament
    from hub.models import Post
    from sponsors.models import Sponsor, SponsorEnquiry

    week_ago = timezone.localtime(now, EAT).date() - timedelta(days=6)
    counts = dict(Event.objects.values_list("status").annotate(n=Count("pk")))
    views = PageView.objects.filter(date__gte=week_ago)
    top = list(
        views.filter(object_type="events.event")
        .values("object_id")
        .annotate(n=Sum("count"))
        .order_by("-n")[:5]
    )
    titles = dict(
        Event.objects.filter(pk__in=[t["object_id"] for t in top]).values_list("pk", "title")
    )
    slugs = dict(
        Event.objects.filter(pk__in=[t["object_id"] for t in top]).values_list("pk", "slug")
    )
    tournament = Tournament.objects.order_by("-year").first()
    football = None
    if tournament:
        matches = tournament.matches.all()
        football = {
            "tournament": tournament,
            "played": matches.filter(status=Match.Status.FULL_TIME).count(),
            "total": matches.count(),
        }
        football["percent"] = (
            round(football["played"] * 100 / football["total"]) if football["total"] else 0
        )
    return {
        "published_upcoming": Event.objects.published().filter(ends_at__gte=now).count(),
        "past": Event.objects.published().filter(ends_at__lt=now).count(),
        "drafts": counts.get(Event.Status.DRAFT, 0),
        "pending": counts.get(Event.Status.PENDING, 0),
        "views_week": _sum(views, "count"),
        "top_pages": [
            {
                "title": titles.get(t["object_id"], "Event"),
                "slug": slugs.get(t["object_id"]),
                "views": t["n"],
                # Bar length relative to the most viewed page (the list is sorted).
                "percent": round(t["n"] * 100 / top[0]["n"]) if top[0]["n"] else 0,
            }
            for t in top
        ],
        "rsvps": RSVP.objects.count(),
        "sponsors": Sponsor.objects.count(),
        "enquiries": SponsorEnquiry.objects.filter(handled=False).count(),
        "football": football,
        "hub_open": Post.objects.published().open().count(),
        "hub_drafts": Post.objects.filter(status=Post.Status.DRAFT).count(),
    }


def _event_rows(events, user: Any = None) -> list[dict[str, Any]]:
    return [
        {"event": e, "rsvps": e.rsvp_count}
        for e in events.annotate(rsvp_count=Count("rsvps", distinct=True))
    ]


TITLES = {"dr", "mr", "mrs", "ms", "miss", "prof", "eng", "hon", "rev"}


def greeting_name(full_name: str) -> str:
    """First name for the greeting, skipping titles ("Dr Amina Approver" -> "Amina")."""
    for word in full_name.split():
        if word.rstrip(".").lower() not in TITLES:
            return word
    return "there"


def overview(user: Any, now: datetime | None = None) -> dict[str, Any]:
    from accounts.models import User
    from core.models import AuditLog
    from events.models import Event

    now = now or timezone.now()
    ctx: dict[str, Any] = {"now": now}
    ctx["greeting_name"] = greeting_name(getattr(user, "full_name", "") or "")
    admin = is_super_admin(user)
    organiser = has_role(user, Role.ORGANISER) and not admin
    if organiser:
        mine = Event.objects.managed_by(user)
        counts = dict(mine.values_list("status").annotate(n=Count("pk", distinct=True)))
        ctx["my_counts"] = [
            (label, value, counts.get(value, 0))
            for value, label in Event.Status.choices
            if value != Event.Status.CANCELLED
        ]
        ctx["my_upcoming"] = _event_rows(
            mine.filter(status=Event.Status.PUBLISHED, ends_at__gte=now).order_by("starts_at")[:5],
            user,
        )
    if has_role(user, Role.APPROVER) or admin:
        pending = Event.objects.filter(status=Event.Status.PENDING).select_related("owner")
        ctx["pending"] = list(pending.order_by("starts_at")[:5])
        ctx["pending_count"] = pending.count()
        from events.permissions import can_approve_events

        ctx["can_approve"] = can_approve_events(user)
    if admin:
        ctx["site"] = site_block(now)
    if not organiser:
        ctx["upcoming"] = _event_rows(
            Event.objects.published().filter(ends_at__gte=now).order_by("starts_at")[:5], user
        )
    if admin:
        roles = dict(
            User.objects.filter(is_active=True)
            .values_list("groups__name")
            .annotate(n=Count("pk"))
            .exclude(groups__name=None)
        )
        ctx["users"] = {
            "total": User.objects.filter(is_active=True).count(),
            "roles": [
                ("Super-admin", User.objects.filter(is_active=True, is_superuser=True).count())
            ]
            + sorted(roles.items()),
            "new_week": User.objects.filter(created_at__gte=now - timedelta(days=7)).count(),
        }
        ctx["activity"] = list(AuditLog.objects.select_related("actor").order_by("-at")[:8])
    ctx["next_event"] = (
        Event.objects.published().filter(starts_at__gte=now).order_by("starts_at").first()
    )
    ctx["has_any"] = bool(organiser or admin or ctx.get("pending") is not None)
    return ctx
