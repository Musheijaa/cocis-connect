from django.core.management.base import BaseCommand

from events.rsvp import send_reminders


class Command(BaseCommand):
    help = (
        "FR-07: email RSVPs 48 h and 3 h before an event. Safe every 15 min. Ticket buyers "
        "are reminded by the ticketing partner."
    )

    def handle(self, *args, **options) -> None:
        count = send_reminders()
        self.stdout.write(f"Queued {count} reminder(s).")
