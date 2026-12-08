from django.core.management.base import BaseCommand

from core.emails import deliver, pending_messages


class Command(BaseCommand):
    help = "Send queued emails that are due. Safe to run from cron every few minutes."

    def handle(self, *args, **options) -> None:
        sent = failed = 0
        for message_id in pending_messages().values_list("pk", flat=True)[:500]:
            if deliver(message_id):
                sent += 1
            else:
                failed += 1
        self.stdout.write(f"Outbox: {sent} sent, {failed} failed.")
