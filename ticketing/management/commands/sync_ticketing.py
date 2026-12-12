"""Pull orders from Custospark for every connected event that is upcoming or ended in the last
30 days (late refunds). Safe to run often; cron-loop.sh runs it every 15 minutes."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.core.management.base import BaseCommand
from django.utils import timezone

from ticketing.models import TicketingLink
from ticketing.sync import CustosparkError, is_configured, sync_link


class Command(BaseCommand):
    help = "Pull ticket orders from Custospark Events."

    def handle(self, *args: Any, **options: Any) -> None:
        if not is_configured():
            self.stdout.write("Custospark is not set up (CUSTOSPARK_API_KEY): nothing to sync.")
            return
        from core.manage_stats import the_dinner
        from ticketing.autoconnect import autoconnect

        try:
            self.stdout.write(f"Dinner: {autoconnect(the_dinner())}")
        except CustosparkError as e:
            self.stderr.write(f"Dinner: {e}")
        since = timezone.now() - timedelta(days=30)
        links = TicketingLink.objects.select_related("event").filter(event__ends_at__gte=since)
        for link in links.exclude(partner_event_ref=""):
            try:
                result = sync_link(link)
            except CustosparkError as e:
                self.stderr.write(f"{link.event.slug}: {e}")
                continue
            self.stdout.write(f"{link.event.slug}: {result}")
