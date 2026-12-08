from django.core.management.base import BaseCommand

from core.retention import purge_personal_data


class Command(BaseCommand):
    help = (
        "Remove personal details past the retention period in the privacy notice. "
        "Reports only, unless --apply is given. Take a backup first (make backup)."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument("--apply", action="store_true", help="Actually anonymise and delete.")

    def handle(self, *args, apply: bool = False, **options) -> None:
        report = purge_personal_data(apply=apply)
        self.stdout.write(
            f"Ticket, RSVP and payment records from events ending on or before {report.cutoff}; "
            f"sponsor enquiries from on or before {report.enquiry_cutoff}."
        )
        for name, count in report.counts.items():
            self.stdout.write(f"  {name}: {count}")
        if not apply:
            self.stdout.write(self.style.WARNING("Dry run: nothing changed. Re-run with --apply."))
        elif report.total:
            self.stdout.write(
                self.style.SUCCESS(f"Done: {report.total} records updated or deleted (audited).")
            )
        else:
            self.stdout.write("Nothing due.")
