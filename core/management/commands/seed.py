"""Load development seed data. Idempotent: safe to run more than once.

Each milestone adds a step to SEED_STEPS (dotted path to a function taking stdout).
"""

from __future__ import annotations

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.module_loading import import_string

SEED_STEPS: list[str] = [
    "core.seed.seed_site_settings",
    "accounts.seed.seed_users",
    "events.seed.seed_events",
    "programme.seed.seed_programme",
    "sponsors.seed.seed_sponsors",
    "tickets.seed.seed_tickets",
    "football.seed.seed_football",
    "elections.seed.seed_elections",
    "archive.seed.seed_archive",
    "core.seed.seed_photos",
    "core.local_photos.seed_local_photos",
]


class Command(BaseCommand):
    help = "Load sample data and one user per role (password: changeme). Development only."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--i-know-this-is-not-production",
            action="store_true",
            help="Allow seeding when DEBUG is False (e.g. a staging server).",
        )

    def handle(self, *args, **options) -> None:
        if not settings.DEBUG and not options["i_know_this_is_not_production"]:
            raise CommandError(
                "Refusing to seed: DEBUG is False. Seed users have the password 'changeme'."
            )
        with transaction.atomic():
            for step in SEED_STEPS:
                self.stdout.write(f"→ {step}")
                import_string(step)(stdout=self.stdout)
        self.stdout.write(
            self.style.SUCCESS("Seed data loaded. Sign in with any seed user / changeme.")
        )
