from django.core.management.base import BaseCommand

from events.rsvp import send_reminders
from tickets.installments import send_installment_reminders


class Command(BaseCommand):
    help = (
        "FR-07: email RSVPs and ticket holders 48 h and 3 h before an event, and remind "
        "installment buyers to pay (deposit, balance date, overdue). Safe every 15 min."
    )

    def handle(self, *args, **options) -> None:
        count = send_reminders()
        installments = send_installment_reminders()
        self.stdout.write(f"Queued {count} reminder(s) and {installments} installment reminder(s).")
        from payments.finance import send_finance_digest

        if send_finance_digest():
            self.stdout.write("Queued the Treasurers' daily money summary.")
