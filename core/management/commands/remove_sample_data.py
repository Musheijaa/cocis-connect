"""Clear the fictional sample data before launch (user decision 2026-12-10).

Keeps: site settings, photos and slides, sponsor tiers, the Career Week series with the Fair
and the Dinner, the football tournament with its 13 course teams, the CoCIS Decides events and
positions, award categories.
Removes: sample accounts (@example.com) and everything they made up: sample events, sponsors,
exhibitors, projects, pitch slots, nominees, football players/fixtures/results, candidate names,
ticket types and every test order, payment, donation, RSVP and enquiry, page-view counts and
the activity log of the test period.

Ownership of the kept events moves to your own Super-admin account, so create it first:
    python manage.py createsuperuser
Without --confirm it only prints what it would do.
"""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

SAMPLE_EMAIL = "@example.com"


class Command(BaseCommand):
    help = "Remove the fictional sample data before launch (dry run unless --confirm)."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--confirm", action="store_true", help="Really delete.")

    def handle(self, *args: Any, **options: Any) -> None:
        from accounts.models import User

        owner = (
            User.objects.filter(is_superuser=True, is_active=True)
            .exclude(email__iendswith=SAMPLE_EMAIL)
            .order_by("pk")
            .first()
        )
        if owner is None:
            raise CommandError(
                "Create your own Super-admin account first (python manage.py createsuperuser): "
                "the kept events need a real owner."
            )
        with transaction.atomic():
            counts = clear_sample_data(owner)
            for label, n in counts.items():
                self.stdout.write(f"  {label}: {n}")
            if not options["confirm"]:
                transaction.set_rollback(True)
                self.stdout.write(self.style.WARNING("Dry run: nothing deleted. Add --confirm."))
                return
            from core.audit import audit

            audit(owner, "site.sample_data_removed", changes={"removed": counts})
        self.stdout.write(self.style.SUCCESS(f"Sample data removed. Events now owned by {owner}."))


def clear_sample_data(owner: Any) -> dict[str, int]:
    """Delete the sample rows; returns counts per kind. Callers own the transaction."""
    from accounts.models import User
    from core.models import AuditLog, EmailOutbox, PageView
    from elections.models import ElectionPosition
    from events.models import RSVP, Announcement, Event, EventSeries, ReminderSent
    from football.models import Match, MatchEvent, Player
    from payments.models import Donation, OfflinePayment, Payment
    from programme.models import Nominee, PitchSlot, Project
    from sponsors.models import Exhibitor, Sponsor, SponsorEnquiry, Sponsorship
    from tickets.models import (
        ContributionRoster,
        FinanceDigest,
        Order,
        OrderLine,
        PaymentNotice,
        ReminderLog,
        Ticket,
        TicketType,
    )

    counts: dict[str, int] = {}

    def gone(label: str, qs: Any) -> None:
        counts[label] = qs.count()
        qs.delete()

    # Money and tickets: every row is test data before launch.
    gone("offline payments", OfflinePayment.objects.all())
    gone("gateway payments", Payment.objects.all())
    gone("payment notices", PaymentNotice.objects.all())
    gone("reminder logs", ReminderLog.objects.all())
    gone("tickets", Ticket.objects.all())
    gone("order lines", OrderLine.objects.all())
    gone("orders", Order.objects.all())
    gone("donations", Donation.objects.all())
    gone("contribution roster", ContributionRoster.objects.all())
    gone("finance digests", FinanceDigest.objects.all())
    gone("ticket types", TicketType.objects.all())
    gone("RSVPs", RSVP.objects.all())
    gone("reminders sent", ReminderSent.objects.all())

    gone("sample events", Event.objects.filter(title__icontains="(sample"))
    gone("sponsorships", Sponsorship.objects.filter(sponsor__is_sample=True))
    gone(
        "exhibitors",
        Exhibitor.objects.filter(Q(sponsor__is_sample=True) | Q(company_name__icontains="(sample")),
    )
    gone("sample sponsors", Sponsor.objects.filter(is_sample=True))
    gone("enquiries", SponsorEnquiry.objects.filter(email__iendswith=SAMPLE_EMAIL))
    gone("nominees", Nominee.objects.all())
    gone("pitch slots", PitchSlot.objects.all())
    gone("projects", Project.objects.filter(title__icontains="(sample"))
    from archive.seed import NEWS

    gone(
        "sample announcements",
        Announcement.objects.filter(
            Q(title__in=[n[2] for n in NEWS]) | Q(title__icontains="(sample")
        ),
    )

    gone("match events", MatchEvent.objects.all())
    gone("matches", Match.objects.all())
    gone("players", Player.objects.all())
    counts["candidate lists cleared"] = ElectionPosition.objects.exclude(candidate_names="").update(
        candidate_names=""
    )
    for s in EventSeries.objects.filter(description__icontains="fictional sample data"):
        # Drop the sentence that says the content is made up.
        kept = [x for x in s.description.split(". ") if "ictional sample data" not in x]
        s.description = ". ".join(kept).rstrip(".") + "."
        s.save(update_fields=["description"])

    sample_users = User.objects.filter(email__iendswith=SAMPLE_EMAIL)
    counts["events moved to your account"] = Event.objects.filter(owner__in=sample_users).update(
        owner=owner
    )
    Event.objects.filter(approved_by__in=sample_users).update(approved_by=owner)
    for e in Event.objects.filter(co_organisers__in=sample_users).distinct():
        e.co_organisers.remove(*sample_users)
    gone("page-view counts", PageView.objects.all())
    gone("activity log (test period)", AuditLog.objects.all())
    gone("emails of the test period", EmailOutbox.objects.all())
    gone("sample accounts", sample_users)
    return counts
