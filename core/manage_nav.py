"""The admin sidebar (/manage/): sections and links for the signed-in user's roles only, with
counters for work waiting on them. Every link is also permission-checked by its view."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from django.http import HttpRequest
from django.urls import reverse

from accounts.roles import Role, has_role, is_super_admin


@dataclass
class NavItem:
    label: str
    url: str
    icon: str
    # View names ("namespace:name") or namespaces ("namespace:") that mark the item active.
    match: tuple[str, ...] = ()
    badge: int = 0
    external: bool = False
    active: bool = False


@dataclass
class NavSection:
    title: str
    items: list[NavItem] = field(default_factory=list)


def _is_active(item: NavItem, view_name: str, path: str) -> bool:
    if item.url == path:
        return True
    for m in item.match:
        if m.endswith(":") and view_name.startswith(m):
            return True
        if m.endswith("/") and path.startswith(m):
            return True
        if view_name == m:
            return True
    return False


def build_nav(request: HttpRequest) -> list[NavSection]:
    from archive.permissions import can_view_impact
    from events.models import Event, EventSeries
    from programme.permissions import can_manage_dinner, can_manage_fair
    from sponsors.models import SponsorEnquiry
    from tickets.models import PaymentNotice

    user: Any = request.user
    organiser = has_role(user, Role.ORGANISER)
    treasurer = has_role(user, Role.TREASURER)
    approver = has_role(user, Role.APPROVER)
    admin = is_super_admin(user)
    # The Treasurer looks after the Dinner (their menu leads with it); the Super-admin looks
    # after the site and gets no Dinner items (user decision).
    dinner_only = treasurer and not admin
    sections: list[NavSection] = [
        NavSection("", [NavItem("Overview", reverse("core:manage"), "grid", ("core:manage",))])
    ]
    if treasurer:
        from payments.finance_views import default_series
        from payments.models import OfflinePayment

        fs = default_series()
        if fs is not None:
            sections.append(
                NavSection(
                    "Finance",
                    [
                        NavItem(
                            "Dashboard",
                            reverse("finance:dashboard", args=[fs.slug]),
                            "wallet",
                            ("finance:dashboard",),
                        ),
                        NavItem(
                            "Payments",
                            reverse("finance:payments", args=[fs.slug]),
                            "ticket",
                            ("finance:payments", "finance:reverse"),
                        ),
                        NavItem(
                            "Record payment",
                            reverse("finance:record", args=[fs.slug]),
                            "plus",
                            ("finance:record",),
                        ),
                        NavItem(
                            "Installments",
                            reverse("finance:instalments", args=[fs.slug]),
                            "clock",
                            ("finance:instalments",),
                        ),
                        NavItem(
                            "Sponsorships",
                            reverse("finance:sponsorships", args=[fs.slug]),
                            "handshake",
                            ("finance:sponsorships", "sponsors_manage:"),
                        ),
                        NavItem(
                            "Second approvals",
                            reverse("finance:approvals"),
                            "shield",
                            ("finance:approvals",),
                            badge=OfflinePayment.objects.filter(
                                status=OfflinePayment.Status.PENDING_APPROVAL
                            ).count(),
                        ),
                    ],
                )
            )
    if dinner_only:
        from core.manage_stats import the_dinner

        d = the_dinner()
        if d is not None:
            items = [
                NavItem(
                    "Orders & notices",
                    reverse("payments_manage:dashboard"),
                    "ticket",
                    ("payments_manage:dashboard", "payments_manage:order"),
                    badge=PaymentNotice.objects.filter(
                        order__event=d, status=PaymentNotice.Status.PENDING
                    ).count(),
                ),
            ]
            if d.contribution_target_ugx:
                items.append(
                    NavItem(
                        "Contributions",
                        reverse("payments_manage:contributions", args=[d.slug]),
                        "chart",
                        ("payments_manage:contributions",),
                    )
                )
            items += [
                NavItem(
                    "Ticket types",
                    reverse("tickets_manage:ticket_types"),
                    "cog",
                    (
                        "tickets_manage:ticket_types",
                        "tickets_manage:ticket_type_new",
                        "tickets_manage:ticket_type_edit",
                        "tickets_manage:ticket_type_delete",
                    ),
                ),
                NavItem(
                    "Check-in",
                    reverse("tickets_manage:checkin", args=[d.slug]),
                    "shield",
                    ("tickets_manage:checkin",),
                ),
                NavItem(
                    "Guest list",
                    reverse("events_manage:attendees", args=[d.slug]),
                    "users",
                    ("events_manage:attendees",),
                ),
            ]
            if d.series_id and can_manage_dinner(user, d.series):
                items.append(
                    NavItem(
                        "Awards",
                        reverse("programme_manage:awards", args=[d.series.slug]),
                        "trophy",
                        (f"/manage/career-week/{d.series.slug}/awards/",),
                    )
                )
            sections.append(NavSection("The Dinner", items))

    events = NavSection("Events")
    if organiser or admin:
        events.items += [
            NavItem(
                "All events" if admin else "My events",
                reverse("events_manage:list"),
                "calendar",
                (
                    "events_manage:list",
                    "events_manage:edit",
                    "events_manage:announcements",
                    "events_manage:attendees",
                    "tickets_manage:checkin",
                    "elections_manage:",
                    "archive_manage:event_gallery",
                ),
            ),
            NavItem(
                "New event", reverse("events_manage:create"), "plus", ("events_manage:create",)
            ),
        ]
    if approver or admin:
        events.items.append(
            NavItem(
                "Approvals",
                reverse("events_manage:approvals"),
                "shield",
                ("events_manage:approvals", "events_manage:reject"),
                badge=Event.objects.filter(status=Event.Status.PENDING).count(),
            )
        )
    if events.items:
        sections.append(events)

    for series in EventSeries.objects.filter(kind=EventSeries.Kind.CAREER_WEEK).select_related(
        "fair_event", "dinner_event"
    ):
        if dinner_only:
            break
        fair, dinner = can_manage_fair(user, series), can_manage_dinner(user, series)
        if not (fair or dinner):
            continue
        cw = NavSection(series.name.replace("CoCIS ", ""))
        prefix = f"/manage/career-week/{series.slug}/"
        if fair:
            cw.items += [
                NavItem(
                    "Fair projects",
                    reverse("programme_manage:projects", args=[series.slug]),
                    "briefcase",
                    (prefix + "projects/",),
                ),
                NavItem(
                    "Pitching schedule",
                    reverse("programme_manage:pitch_slots", args=[series.slug]),
                    "calendar",
                    (prefix + "pitch-slots/",),
                ),
                NavItem(
                    "Exhibitors",
                    reverse("programme_manage:exhibitors", args=[series.slug]),
                    "handshake",
                    (prefix + "exhibitors/",),
                ),
            ]
        if dinner:
            cw.items.append(
                NavItem(
                    "Awards",
                    reverse("programme_manage:awards", args=[series.slug]),
                    "trophy",
                    (prefix + "awards/",),
                )
            )
        sections.append(cw)

    from core.views import _managed_tournaments

    tournaments = [] if dinner_only else _managed_tournaments(user)
    if tournaments:
        sections.append(
            NavSection(
                "Football",
                [
                    NavItem(
                        t.name.replace("CoCIS ", ""),
                        reverse("football_manage:dashboard", args=[t.year]),
                        "trophy",
                        (f"/manage/football/{t.year}/",),
                    )
                    for t in tournaments
                ],
            )
        )

    if treasurer:
        sections.append(
            NavSection(
                "Other money" if dinner_only else "Money",
                (
                    []
                    if dinner_only
                    else [
                        NavItem(
                            "Payments",
                            reverse("payments_manage:dashboard"),
                            "ticket",
                            ("payments_manage:dashboard", "payments_manage:order"),
                            badge=PaymentNotice.objects.filter(
                                status=PaymentNotice.Status.PENDING
                            ).count(),
                        ),
                        NavItem(
                            "Ticket types",
                            reverse("tickets_manage:ticket_types"),
                            "cog",
                            ("tickets_manage:",),
                        ),
                    ]
                )
                + [
                    NavItem(
                        "Donations",
                        reverse("payments_manage:donations"),
                        "heart",
                        ("payments_manage:donations",),
                    ),
                    NavItem(
                        "Sponsors",
                        reverse("sponsors_manage:list"),
                        "handshake",
                        (
                            "sponsors_manage:list",
                            "sponsors_manage:sponsor_create",
                            "sponsors_manage:sponsor_edit",
                        ),
                    ),
                    NavItem(
                        "Enquiries",
                        reverse("sponsors_manage:enquiries"),
                        "inbox",
                        ("sponsors_manage:enquiries",),
                        badge=SponsorEnquiry.objects.filter(handled=False).count(),
                    ),
                ],
            )
        )

    if can_view_impact(user):
        sections.append(
            NavSection(
                "Reports",
                [
                    NavItem(
                        "Impact reports",
                        reverse("archive_manage:impact_index"),
                        "chart",
                        (
                            "archive_manage:impact_index",
                            "archive_manage:impact_event",
                            "archive_manage:impact_series",
                        ),
                    )
                ],
            )
        )

    if admin:
        sections.append(_administration(treasurer))

    match = getattr(request, "resolver_match", None)
    view_name = match.view_name if match else ""
    for section in sections:
        for item in section.items:
            item.active = _is_active(item, view_name, request.path)
    return sections


def _administration(treasurer: bool) -> NavSection:
    """Super-admin: people, the activity log, failed emails, and (unless they are also a
    Treasurer, who has it under Finance) the second approval of large payments."""
    from core.superadmin import failed_emails
    from payments.models import OfflinePayment

    items = [
        NavItem(
            "People and roles",
            reverse("core:people"),
            "users",
            ("core:people", "core:person", "core:invite"),
        ),
        NavItem("Activity log", reverse("core:activity"), "clock", ("core:activity",)),
        NavItem(
            "Emails not sent",
            reverse("core:emails"),
            "mail",
            ("core:emails",),
            badge=failed_emails().count(),
        ),
    ]
    if not treasurer:
        items.append(
            NavItem(
                "Payment approvals",
                reverse("finance:approvals"),
                "wallet",
                ("finance:approvals",),
                badge=OfflinePayment.objects.filter(
                    status=OfflinePayment.Status.PENDING_APPROVAL
                ).count(),
            )
        )
    return NavSection("Administration", items)
