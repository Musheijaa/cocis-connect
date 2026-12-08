from django.core.management.base import BaseCommand

from tickets.services import expire_orders


class Command(BaseCommand):
    help = "Cancel pending orders whose stock hold has expired. Safe to run every few minutes."

    def handle(self, *args, **options) -> None:
        self.stdout.write(f"Expired {expire_orders()} order(s).")
