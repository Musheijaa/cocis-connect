"""Treasurer role (docs/TREASURER_PLAN.md): InstallmentReminder becomes ReminderLog (rows kept)
with manual reminders once per day; TicketType gets a minimum installment, defaulting to the
deposit; the Treasurers' daily digest log."""

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


def min_from_deposit(apps, schema_editor):
    TicketType = apps.get_model("tickets", "TicketType")
    for tt in TicketType.objects.filter(installment_deposit_ugx__gt=0):
        tt.min_installment_ugx = tt.installment_deposit_ugx
        tt.save(update_fields=["min_installment_ugx"])


class Migration(migrations.Migration):
    dependencies = [
        ("tickets", "0003_payment_notices_and_reminders"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RenameModel("InstallmentReminder", "ReminderLog"),
        migrations.RemoveConstraint(model_name="reminderlog", name="unique_installment_reminder"),
        migrations.AddField(
            model_name="reminderlog",
            name="sent_on",
            field=models.DateField(default=django.utils.timezone.localdate),
        ),
        migrations.AddField(
            model_name="reminderlog",
            name="sent_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddConstraint(
            model_name="reminderlog",
            constraint=models.UniqueConstraint(
                condition=models.Q(("kind", "manual"), _negated=True),
                fields=("order", "kind"),
                name="unique_installment_reminder",
            ),
        ),
        migrations.AddConstraint(
            model_name="reminderlog",
            constraint=models.UniqueConstraint(
                condition=models.Q(("kind", "manual")),
                fields=("order", "kind", "sent_on"),
                name="unique_manual_reminder_per_day",
            ),
        ),
        migrations.AddField(
            model_name="tickettype",
            name="min_installment_ugx",
            field=models.PositiveBigIntegerField(
                default=0,
                help_text="Smallest part-payment the Treasurer may record, per ticket, unless the "
                "payment clears the balance. 0 = no minimum.",
                verbose_name="minimum installment (UGX)",
            ),
        ),
        migrations.RunPython(min_from_deposit, migrations.RunPython.noop),
        migrations.CreateModel(
            name="FinanceDigest",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("day", models.DateField(unique=True)),
                ("sent_at", models.DateTimeField(auto_now_add=True)),
            ],
        ),
    ]
